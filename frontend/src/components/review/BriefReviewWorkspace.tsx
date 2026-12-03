/*
 * WHAT THIS FILE IS FOR
 *   The review screen: the six-column brief table with accept/edit/reject per row, progress, manual rows,
 *   Do-Not-Change management, finalisation and exports.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Rows from GET /sessions/{id}/brief; decisions via PATCH rows (decideSessionRow), finalise via POST finalize
 *   (lib/api.ts); validation from lib/review-summary.ts; hosts ManualRowForm, DoNotChangeManager, ExportDeliverables.
 *
 * ON THE FRONTEND
 *   The main deliverable: Element | Current | New | Location | Reason | Source, with review controls.
 */
"use client";

import {
  Check,
  CheckCircle2,
  Clock,
  Crosshair,
  Lock,
  Pencil,
  Plus,
  Save,
  X,
  XCircle,
} from "lucide-react";
import { useMemo, useState } from "react";
import { Alert } from "@/components/ui/Alert";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import {
  computeReviewProgress,
  validateRowEditValue,
} from "@/lib/review-summary";
import type { AnalysisSessionState } from "@/lib/use-analysis-session";
import type {
  BriefRow,
  DoNotChange,
  DoNotChangeCreateRequest,
  DoNotChangeUpdateRequest,
  FinalizeResponse,
  ManualRowRequest,
  RowDecisionRequest,
  RowOrigin,
  RowStatus,
} from "@/lib/types";
import { DoNotChangeManager } from "./DoNotChangeManager";
import { ExportDeliverables } from "./ExportDeliverables";
import { ManualRowForm } from "./ManualRowForm";

interface BriefReviewWorkspaceProps {
  session: AnalysisSessionState;
  onDecideRow: (rowId: string, decision: RowDecisionRequest) => Promise<BriefRow | null>;
  onAddManualRow: (input: ManualRowRequest) => Promise<BriefRow | null>;
  onAddDoNotChangeGroup: (input: DoNotChangeCreateRequest) => Promise<DoNotChange | null>;
  onUpdateDoNotChangeGroup: (
    groupName: string,
    input: DoNotChangeUpdateRequest,
  ) => Promise<DoNotChange | null>;
  onDeleteDoNotChangeGroup: (groupName: string) => Promise<boolean>;
  onFinalize: () => Promise<FinalizeResponse | null>;
  onInspectElement: (elementId: string) => void;
}

function originTone(origin: RowOrigin): "accent" | "warning" | "success" | "neutral" {
  switch (origin) {
    case "requested":
    case "implied":
      return "accent";
    case "ai_suggested":
      return "warning";
    case "from_answer":
      return "success";
    case "manual":
      return "neutral";
  }
}

function originLabel(origin: RowOrigin): string {
  switch (origin) {
    case "requested":
      return "Requested";
    case "implied":
      return "Implied";
    case "ai_suggested":
      return "AI-suggested";
    case "from_answer":
      return "From answer";
    case "manual":
      return "Manual";
  }
}

function statusBadge(status: RowStatus) {
  switch (status) {
    case "pending":
      return <Badge tone="warning">Pending</Badge>;
    case "accepted":
      return (
        <Badge tone="success">
          <CheckCircle2 className="h-3 w-3" />
          Accepted
        </Badge>
      );
    case "edited":
      return (
        <Badge tone="accent">
          <Pencil className="h-3 w-3" />
          Edited
        </Badge>
      );
    case "rejected":
      return (
        <Badge tone="danger">
          <XCircle className="h-3 w-3" />
          Rejected
        </Badge>
      );
    case "deferred":
      return (
        <Badge tone="neutral">
          <Clock className="h-3 w-3" />
          Deferred
        </Badge>
      );
  }
}

function rowBorderClass(status: RowStatus): string {
  switch (status) {
    case "accepted":
      return "border-success-border";
    case "edited":
      return "border-accent-border";
    case "rejected":
      return "border-error-border";
    case "deferred":
      return "border-line-strong";
    case "pending":
      return "border-line";
  }
}

export function BriefReviewWorkspace({
  session,
  onDecideRow,
  onAddManualRow,
  onAddDoNotChangeGroup,
  onUpdateDoNotChangeGroup,
  onDeleteDoNotChangeGroup,
  onFinalize,
  onInspectElement,
}: BriefReviewWorkspaceProps) {
  const isFinal = session.phase === "final";
  const isInteractive = session.phase === "in_review";
  const finalVersion =
    session.finalSnapshot?.final_version ?? session.sessionState?.final_version ?? 0;
  const finalizedAt = session.finalSnapshot?.finalized_at ?? null;
  const nextFinalVersion = finalVersion + 1;

  // Transient local UI state only (unsaved edits + inline confirmations + manual form toggle).
  const [showManualForm, setShowManualForm] = useState(false);
  const [confirmFinalize, setConfirmFinalize] = useState(false);
  const [editingRowId, setEditingRowId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState("");
  const [editValidationError, setEditValidationError] = useState<string | null>(null);
  const [confirmRejectRowId, setConfirmRejectRowId] = useState<string | null>(null);

  const progress = useMemo(() => computeReviewProgress(session.rows), [session.rows]);
  const progressPercent =
    progress.total > 0 ? Math.round((progress.decided / progress.total) * 100) : 0;

  const knownElementIds = useMemo(() => {
    const set = new Set<string>();
    for (const el of session.elements) {
      set.add(el.id);
    }
    return set;
  }, [session.elements]);

  const handleStartEdit = (row: BriefRow) => {
    setConfirmRejectRowId(null);
    setEditingRowId(row.id);
    setEditDraft(row.new_value);
    setEditValidationError(null);
  };

  const handleCancelEdit = () => {
    setEditingRowId(null);
    setEditDraft("");
    setEditValidationError(null);
  };

  const handleSaveEdit = async (rowId: string) => {
    const validation = validateRowEditValue(editDraft);
    if (!validation.valid) {
      setEditValidationError(validation.error);
      return;
    }

    setEditValidationError(null);
    const updated = await onDecideRow(rowId, {
      status: "edited",
      new_value: validation.trimmed,
    });
    // Only close the editor when persisted; on API failure keep unsaved text so user can retry.
    if (updated) {
      setEditingRowId(null);
      setEditDraft("");
    }
  };

  const handleConfirmReject = async (rowId: string) => {
    const updated = await onDecideRow(rowId, { status: "rejected" });
    if (updated) {
      setConfirmRejectRowId(null);
    }
  };

  const handleConfirmFinalize = async () => {
    const res = await onFinalize();
    if (res) {
      setConfirmFinalize(false);
      setShowManualForm(false);
      setEditingRowId(null);
      setConfirmRejectRowId(null);
    }
  };

  return (
    <div className="space-y-6">
      {/* Phase & Finalization Readiness Banner */}
      {isFinal ? (
        <Alert tone="success" title={`Brief finalized (v${finalVersion}) — immutable snapshot locked`}>
          All {progress.total} brief rows and {session.doNotChange.length} Do-Not-Change groups
          are locked in Final v{finalVersion}
          {finalizedAt ? ` (${finalizedAt})` : ""}. All review controls are read-only; artwork
          inspection remains available.
        </Alert>
      ) : progress.isReadyForFinalization ? (
        <Alert tone="success" title="All brief rows decided — ready to finalize">
          All {progress.total} rows have a recorded decision ({progress.accepted} accepted,{" "}
          {progress.edited} edited, {progress.rejected} rejected
          {progress.deferred > 0 ? `, ${progress.deferred} deferred` : ""}). Review the
          finalization summary below to lock an immutable brief version.
        </Alert>
      ) : (
        <Alert tone="info" title="Review required before finalization">
          {progress.pending} of {progress.total} row{progress.total === 1 ? "" : "s"}{" "}
          {progress.pending === 1 ? "is" : "are"} still pending. Accept, edit, reject, or defer
          every row to unlock brief finalization.
        </Alert>
      )}

      {/* Review Progress & Rows Card */}
      <Card>
        <CardHeader
          title={isFinal ? "Finalized Revision Brief" : "Brief Review Workspace"}
          description={
            isFinal
              ? "Locked revision brief rows persisted in the session checkpoint."
              : "Review each candidate change against the artwork. Decisions persist immediately to the backend."
          }
          badge={
            isFinal ? (
              <Badge tone="success">
                <Lock className="h-3 w-3" />
                Final v{finalVersion}
              </Badge>
            ) : progress.isReadyForFinalization ? (
              <Badge tone="success">Ready for finalization</Badge>
            ) : (
              <Badge tone="warning">{progress.pending} pending</Badge>
            )
          }
          action={
            isInteractive && !showManualForm ? (
              <Button
                variant="secondary"
                size="sm"
                icon={<Plus className="h-3.5 w-3.5" />}
                onClick={() => setShowManualForm(true)}
              >
                Add Manual Row
              </Button>
            ) : null
          }
        />

        {/* Progress Summary Strip */}
        <div className="space-y-3 border-b border-line-muted bg-surface-secondary px-6 py-4">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-medium text-ink">
              Review progress: {progress.decided} of {progress.total} decided ({progressPercent}%)
            </span>
            {progress.deferred > 0 ? (
              <span className="text-[11px] text-ink-muted">
                Deferred rows count as decided for readiness, not as approved.
              </span>
            ) : null}
          </div>

          <div
            className="h-2 w-full overflow-hidden rounded-full bg-line"
            role="progressbar"
            aria-valuenow={progress.decided}
            aria-valuemin={0}
            aria-valuemax={progress.total}
            aria-label="Brief rows decided"
          >
            <div
              className="h-full rounded-full bg-accent transition-all duration-200"
              style={{ width: `${progressPercent}%` }}
            />
          </div>

          <dl className="grid grid-cols-3 gap-2 pt-1 text-xs sm:grid-cols-6">
            <div className="rounded-lg border border-line bg-surface px-3 py-2">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                Total
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">{progress.total}</dd>
            </div>
            <div className="rounded-lg border border-line bg-surface px-3 py-2">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-warning-text">
                Pending
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">
                {progress.pending}
              </dd>
            </div>
            <div className="rounded-lg border border-line bg-surface px-3 py-2">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-success-text">
                Accepted
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">
                {progress.accepted}
              </dd>
            </div>
            <div className="rounded-lg border border-line bg-surface px-3 py-2">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-accent-text">
                Edited
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">{progress.edited}</dd>
            </div>
            <div className="rounded-lg border border-line bg-surface px-3 py-2">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-error-text">
                Rejected
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">
                {progress.rejected}
              </dd>
            </div>
            <div className="rounded-lg border border-line bg-surface px-3 py-2">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                Deferred
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">
                {progress.deferred}
              </dd>
            </div>
          </dl>
        </div>

        {/* Manual Row Creation Form */}
        {isInteractive && showManualForm ? (
          <div className="border-b border-line-muted p-6">
            <ManualRowForm
              elements={session.elements}
              submitting={session.manualRowSubmitting}
              apiError={session.manualRowError}
              onSubmit={onAddManualRow}
              onCancel={() => setShowManualForm(false)}
            />
          </div>
        ) : null}

        {/* Row List */}
        {session.rows.length === 0 ? (
          <div className="p-6 text-xs text-ink-muted">No brief rows were generated.</div>
        ) : (
          <ul className="space-y-4 p-6" aria-label="Revision brief rows">
            {session.rows.map((row) => {
              const isPendingRequest = Boolean(session.rowDecisionPending[row.id]);
              const rowApiError = session.rowDecisionErrors[row.id] ?? null;
              const isEditing = editingRowId === row.id;
              const isConfirmingReject = confirmRejectRowId === row.id;
              const inspectableIds = row.element_ids.filter((id) => knownElementIds.has(id));

              return (
                <li
                  key={row.id}
                  className={`space-y-3 rounded-xl border bg-surface-secondary p-4 transition-colors ${rowBorderClass(row.status)}`}
                >
                  {/* Row Header */}
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-mono text-xs font-semibold text-ink">{row.id}</span>
                        <Badge tone={originTone(row.origin)}>{originLabel(row.origin)}</Badge>
                        <Badge tone="neutral">{row.theme}</Badge>
                        {statusBadge(row.status)}
                      </div>
                      <h3 className="break-words text-sm font-semibold text-ink">{row.element}</h3>
                    </div>

                    {/* Linked Artwork Elements */}
                    {inspectableIds.length > 0 ? (
                      <div className="flex flex-wrap items-center gap-1.5">
                        {inspectableIds.map((eid) => (
                          <button
                            key={eid}
                            type="button"
                            onClick={() => onInspectElement(eid)}
                            className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 font-mono text-[11px] font-medium text-accent-text hover:border-accent-border hover:bg-accent-soft cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus"
                          >
                            <Crosshair className="h-3 w-3" />
                            Inspect {eid}
                          </button>
                        ))}
                      </div>
                    ) : null}
                  </div>

                  {/* Current vs Proposed New Value */}
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div className="min-w-0 rounded-lg border border-line bg-surface p-3">
                      <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                        Current Value on Artwork
                      </p>
                      <p className="mt-1 break-words font-mono text-xs text-ink-secondary">
                        {row.current_value || "—"}
                      </p>
                    </div>

                    <div className="min-w-0 rounded-lg border border-accent-border bg-surface p-3">
                      <p className="text-[10px] font-semibold uppercase tracking-wider text-accent-text">
                        Proposed New Value
                      </p>
                      {isEditing ? (
                        <div className="mt-1.5 space-y-2">
                          <label htmlFor={`edit-row-${row.id}`} className="sr-only">
                            Edit proposed new value for {row.id}
                          </label>
                          <textarea
                            id={`edit-row-${row.id}`}
                            rows={2}
                            value={editDraft}
                            disabled={isPendingRequest}
                            onChange={(e) => {
                              setEditDraft(e.target.value);
                              setEditValidationError(null);
                            }}
                            className="w-full rounded-md border border-line-strong bg-surface-input px-2.5 py-1.5 font-mono text-xs text-ink focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus disabled:bg-surface-disabled"
                          />
                          {editValidationError ? (
                            <p role="alert" className="text-[11px] font-medium text-error-text">
                              {editValidationError}
                            </p>
                          ) : null}
                          <div className="flex flex-wrap items-center gap-2">
                            <Button
                              variant="primary"
                              size="sm"
                              loading={isPendingRequest}
                              icon={<Save className="h-3.5 w-3.5" />}
                              onClick={() => void handleSaveEdit(row.id)}
                            >
                              Save Edit
                            </Button>
                            <Button
                              variant="secondary"
                              size="sm"
                              disabled={isPendingRequest}
                              icon={<X className="h-3.5 w-3.5" />}
                              onClick={handleCancelEdit}
                            >
                              Cancel
                            </Button>
                          </div>
                        </div>
                      ) : (
                        <p className="mt-1 break-words font-mono text-xs font-medium text-accent-text">
                          {row.new_value}
                        </p>
                      )}
                    </div>
                  </div>

                  {/* Metadata & Evidence */}
                  <dl className="grid grid-cols-1 gap-2 text-xs sm:grid-cols-3">
                    <div className="min-w-0">
                      <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                        Location
                      </dt>
                      <dd className="mt-0.5 break-words text-ink-secondary">
                        {row.location || "—"}
                      </dd>
                    </div>
                    <div className="min-w-0">
                      <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                        Reason
                      </dt>
                      <dd className="mt-0.5 break-words text-ink-secondary">{row.reason}</dd>
                    </div>
                    <div className="min-w-0">
                      <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                        Source &amp; Evidence
                      </dt>
                      <dd className="mt-0.5 break-words text-ink-secondary">{row.source}</dd>
                    </div>
                  </dl>

                  {row.flags.length > 0 ? (
                    <div className="flex flex-wrap items-center gap-1.5">
                      {row.flags.map((flag) => (
                        <span
                          key={flag}
                          className="rounded border border-line bg-surface px-2 py-0.5 font-mono text-[10px] text-ink-muted"
                        >
                          {flag}
                        </span>
                      ))}
                    </div>
                  ) : null}

                  {/* Per-row API Error */}
                  {rowApiError ? (
                    <Alert tone="error" title={`Could not save decision for ${row.id}`}>
                      {rowApiError.message}
                    </Alert>
                  ) : null}

                  {/* Reject Confirmation Prompt */}
                  {isInteractive && isConfirmingReject ? (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-error-border bg-error-bg px-3.5 py-2.5 text-xs text-error-text">
                      <span>
                        Reject {row.id}?
                        {row.element_ids.length > 0
                          ? " Linked artwork elements will be added to Do-Not-Change."
                          : ""}
                      </span>
                      <div className="flex items-center gap-2">
                        <Button
                          variant="danger"
                          size="sm"
                          loading={isPendingRequest}
                          onClick={() => void handleConfirmReject(row.id)}
                        >
                          Confirm Reject
                        </Button>
                        <Button
                          variant="secondary"
                          size="sm"
                          disabled={isPendingRequest}
                          onClick={() => setConfirmRejectRowId(null)}
                        >
                          Cancel
                        </Button>
                      </div>
                    </div>
                  ) : null}

                  {/* Interactive Review Actions (only in `in_review`, hidden in `final`) */}
                  {isInteractive && !isEditing ? (
                    <div className="flex flex-wrap items-center gap-2 border-t border-line-muted pt-3">
                      <Button
                        variant={row.status === "accepted" ? "primary" : "secondary"}
                        size="sm"
                        disabled={isPendingRequest}
                        loading={isPendingRequest}
                        icon={<Check className="h-3.5 w-3.5" />}
                        onClick={() => {
                          setConfirmRejectRowId(null);
                          void onDecideRow(row.id, { status: "accepted" });
                        }}
                      >
                        {row.status === "accepted" ? "Accepted" : "Accept"}
                      </Button>

                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={isPendingRequest}
                        icon={<Pencil className="h-3.5 w-3.5" />}
                        onClick={() => handleStartEdit(row)}
                      >
                        Edit
                      </Button>

                      <Button
                        variant="danger"
                        size="sm"
                        disabled={isPendingRequest}
                        icon={<XCircle className="h-3.5 w-3.5" />}
                        onClick={() => setConfirmRejectRowId(row.id)}
                      >
                        Reject
                      </Button>

                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={isPendingRequest}
                        icon={<Clock className="h-3.5 w-3.5" />}
                        onClick={() => {
                          setConfirmRejectRowId(null);
                          void onDecideRow(row.id, { status: "deferred" });
                        }}
                      >
                        {row.status === "deferred" ? "Deferred" : "Defer"}
                      </Button>
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      {/* Do-Not-Change Protected Groups Manager */}
      <DoNotChangeManager
        groups={session.doNotChange}
        elements={session.elements}
        isInteractive={isInteractive}
        mutating={session.dncMutating}
        apiError={session.dncError}
        onAddGroup={onAddDoNotChangeGroup}
        onUpdateGroup={onUpdateDoNotChangeGroup}
        onDeleteGroup={onDeleteDoNotChangeGroup}
        onInspectElement={onInspectElement}
      />

      {/* Finalization & Immutable Versioning Section */}
      <Card>
        <CardHeader
          title={isFinal ? `Finalized Brief Snapshot (v${finalVersion})` : "Finalize Revision Brief"}
          description={
            isFinal
              ? "Immutable brief version persisted in the backend checkpoint. Download deliverables below."
              : "Lock all reviewed rows and Do-Not-Change groups into an immutable brief version."
          }
          badge={
            isFinal ? (
              <Badge tone="success">
                <Lock className="h-3 w-3" />
                Final v{finalVersion}
              </Badge>
            ) : progress.isReadyForFinalization ? (
              <Badge tone="success">Ready to finalize</Badge>
            ) : (
              <Badge tone="warning">
                {progress.total === 0 ? "No rows" : `${progress.pending} pending`}
              </Badge>
            )
          }
        />

        <div className="space-y-4 p-6">
          <dl className="grid grid-cols-2 gap-2.5 text-xs sm:grid-cols-3 lg:grid-cols-6">
            <div className="rounded-lg border border-line bg-surface-secondary px-3 py-2">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                Total Rows
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">{progress.total}</dd>
            </div>
            <div className="rounded-lg border border-line bg-surface-secondary px-3 py-2">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-success-text">
                Accepted
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">
                {progress.accepted}
              </dd>
            </div>
            <div className="rounded-lg border border-line bg-surface-secondary px-3 py-2">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-accent-text">
                Edited
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">{progress.edited}</dd>
            </div>
            <div className="rounded-lg border border-line bg-surface-secondary px-3 py-2">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-error-text">
                Rejected
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">
                {progress.rejected}
              </dd>
            </div>
            <div className="rounded-lg border border-line bg-surface-secondary px-3 py-2">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                Deferred
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">
                {progress.deferred}
              </dd>
            </div>
            <div className="rounded-lg border border-line bg-surface-secondary px-3 py-2">
              <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                DNC Groups
              </dt>
              <dd className="mt-0.5 font-mono text-sm font-semibold text-ink">
                {session.doNotChange.length}
              </dd>
            </div>
          </dl>

          {progress.deferred > 0 ? (
            <p className="text-[11px] text-ink-muted">
              Note: {progress.deferred} deferred row{progress.deferred === 1 ? "" : "s"} count as
              decided for finalization readiness, but are not marked as approved changes.
            </p>
          ) : null}

          {session.finalizeError ? (
            <Alert tone="error" title="Could not finalize brief">
              {session.finalizeError.message}
            </Alert>
          ) : null}

          {isFinal ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-success-border bg-success-bg px-4 py-3 text-xs text-success-text">
              <span className="inline-flex items-center gap-2 font-medium">
                <Lock className="h-3.5 w-3.5 shrink-0" />
                Locked as Final v{finalVersion}
                {finalizedAt ? ` · ${finalizedAt}` : ""}
              </span>
              <span className="text-[11px] opacity-90">Read-only · Ready for export</span>
            </div>
          ) : confirmFinalize ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-warning-border bg-warning-bg px-4 py-3 text-xs text-warning-text">
              <div className="space-y-0.5">
                <p className="font-semibold">Confirm finalization as Final v{nextFinalVersion}?</p>
                <p className="text-[11px] opacity-95">
                  This creates an immutable snapshot of all {progress.total} rows and{" "}
                  {session.doNotChange.length} Do-Not-Change groups. Row edits, manual rows, and
                  Do-Not-Change updates will be permanently locked.
                </p>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <Button
                  variant="primary"
                  size="sm"
                  loading={session.finalizing}
                  icon={<Lock className="h-3.5 w-3.5" />}
                  onClick={() => void handleConfirmFinalize()}
                >
                  {session.finalizing ? "Finalizing…" : "Confirm & Lock Brief"}
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={session.finalizing}
                  onClick={() => setConfirmFinalize(false)}
                >
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line-muted pt-3">
              <p className="text-xs text-ink-muted">
                {progress.isReadyForFinalization
                  ? "All rows are decided. Finalizing locks the brief and persists an immutable version."
                  : progress.total === 0
                    ? "At least one brief row is required before finalizing."
                    : `Decide the remaining ${progress.pending} pending row${progress.pending === 1 ? "" : "s"} to enable finalization.`}
              </p>
              <Button
                variant="primary"
                size="md"
                disabled={
                  !progress.isReadyForFinalization ||
                  session.finalizing ||
                  session.dncMutating ||
                  session.manualRowSubmitting
                }
                loading={session.finalizing}
                icon={<Lock className="h-4 w-4" />}
                onClick={() => setConfirmFinalize(true)}
              >
                Finalize Brief
              </Button>
            </div>
          )}
        </div>
      </Card>

      {/* Export Deliverables (only when finalized) */}
      {isFinal ? (
        <ExportDeliverables
          sessionId={session.sessionId}
          finalVersion={finalVersion}
          finalizedAt={finalizedAt}
        />
      ) : null}
    </div>
  );
}
