"use client";

import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  CheckCheck,
  Lock,
  Pencil,
  Plus,
  Search,
  ShieldCheck,
  X,
} from "lucide-react";
import { ApiError, addManualRow, decideRow, finalizeSession } from "@/lib/api";
import type { BriefRow, DoNotChange as DoNotChangeGroup } from "@/lib/types";
import { DoNotChange } from "./DoNotChange";

interface BriefTableProps {
  sessionId: string;
  rows: BriefRow[];
  doNotChange: DoNotChangeGroup[];
  warnings: string[];
  fallbacks: string[];
  isFinal: boolean;
  onRowsUpdated: (rows: BriefRow[], doNotChange?: DoNotChangeGroup[]) => void;
  onRefreshBrief: () => Promise<void>;
  onSelectElementIds: (ids: string[]) => void;
  onFinalized: (finalVersion: number) => void;
}

const ORIGIN_BADGE: Record<string, { label: string; cls: string }> = {
  requested: { label: "Requested", cls: "bg-emerald-100 text-emerald-900" },
  implied: { label: "Implied (rule)", cls: "bg-sky-100 text-sky-900" },
  ai_suggested: { label: "AI-suggested", cls: "bg-purple-100 text-purple-900" },
  from_answer: { label: "From answer", cls: "bg-cyan-100 text-cyan-900" },
  manual: { label: "Manual", cls: "bg-teal-100 text-teal-900" },
};

const STATUS_BADGE: Record<string, string> = {
  pending: "bg-slate-200 text-slate-800",
  accepted: "bg-emerald-600 text-white",
  edited: "bg-[#0072ce] text-white",
  rejected: "bg-red-600 text-white",
  deferred: "bg-amber-500 text-white",
};

type FilterMode = "all" | "pending" | "accepted" | "edited" | "rejected" | "attention";

function confidenceChip(conf: number): { label: string; cls: string } {
  if (conf >= 0.85) return { label: `${Math.round(conf * 100)}% conf`, cls: "bg-emerald-50 text-emerald-800 border-emerald-200" };
  if (conf >= 0.6) return { label: `Check (${Math.round(conf * 100)}%)`, cls: "bg-amber-50 text-amber-800 border-amber-200" };
  return { label: `Low (${Math.round(conf * 100)}%)`, cls: "bg-red-50 text-red-800 border-red-200" };
}

export function BriefTable({
  sessionId,
  rows,
  doNotChange,
  warnings,
  fallbacks,
  isFinal,
  onRowsUpdated,
  onRefreshBrief,
  onSelectElementIds,
  onFinalized,
}: BriefTableProps) {
  const captionId = useId();
  const searchId = useId();
  const manualDialogRef = useRef<HTMLDialogElement>(null);

  const [selectedIdx, setSelectedIdx] = useState(0);
  const [filter, setFilter] = useState<FilterMode>("all");
  const [query, setQuery] = useState("");
  const [editingRowId, setEditingRowId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState("");
  const [busyRowId, setBusyRowId] = useState<string | null>(null);
  const [finalizing, setFinalizing] = useState(false);
  const [dncOpen, setDncOpen] = useState(false);
  const [manualOpen, setManualOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Manual row form fields
  const [mElement, setMElement] = useState("");
  const [mCurrent, setMCurrent] = useState("");
  const [mNew, setMNew] = useState("");
  const [mLocation, setMLocation] = useState("");
  const [mReason, setMReason] = useState("");
  const [mSaving, setMSaving] = useState(false);

  const pendingRows = useMemo(() => rows.filter((r) => r.status === "pending"), [rows]);

  const visibleRows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return rows.filter((r) => {
      if (filter === "pending" && r.status !== "pending") return false;
      if (filter === "accepted" && r.status !== "accepted") return false;
      if (filter === "edited" && r.status !== "edited") return false;
      if (filter === "rejected" && r.status !== "rejected") return false;
      if (filter === "attention" && r.confidence >= 0.85 && r.flags.length === 0) return false;
      if (!q) return true;
      return (
        r.id.toLowerCase().includes(q) ||
        r.element.toLowerCase().includes(q) ||
        r.current_value.toLowerCase().includes(q) ||
        r.new_value.toLowerCase().includes(q) ||
        r.location.toLowerCase().includes(q)
      );
    });
  }, [filter, query, rows]);

  useEffect(() => {
    const dlg = manualDialogRef.current;
    if (!dlg) return;
    if (manualOpen && !dlg.open) dlg.showModal();
    else if (!manualOpen && dlg.open) dlg.close();
  }, [manualOpen]);

  const applyDecision = useCallback(
    async (row: BriefRow, status: "accepted" | "edited" | "rejected" | "deferred", newValue?: string) => {
      if (isFinal || busyRowId) return;
      setError(null);
      setBusyRowId(row.id);
      try {
        const updated = await decideRow(sessionId, row.id, status, newValue);
        const nextRows = rows.map((r) => (r.id === updated.id ? updated : r));
        onRowsUpdated(nextRows);
        if (status === "rejected") {
          await onRefreshBrief();
        }
        setEditingRowId(null);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Could not save row decision.");
      } finally {
        setBusyRowId(null);
      }
    },
    [busyRowId, isFinal, onRefreshBrief, onRowsUpdated, rows, sessionId],
  );

  // Keyboard shortcuts: A (accept), E (edit), R (reject), ArrowUp/ArrowDown (navigate)
  useEffect(() => {
    function onKeyDown(ev: KeyboardEvent) {
      if (isFinal || manualOpen || dncOpen || editingRowId) return;
      const tag = (ev.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (visibleRows.length === 0) return;

      const safeIdx = Math.min(selectedIdx, visibleRows.length - 1);
      const currentRow = visibleRows[safeIdx];
      if (ev.key === "ArrowDown") {
        ev.preventDefault();
        const next = Math.min(visibleRows.length - 1, safeIdx + 1);
        setSelectedIdx(next);
        onSelectElementIds(visibleRows[next].element_ids);
      } else if (ev.key === "ArrowUp") {
        ev.preventDefault();
        const prev = Math.max(0, safeIdx - 1);
        setSelectedIdx(prev);
        onSelectElementIds(visibleRows[prev].element_ids);
      } else if (currentRow && (ev.key === "a" || ev.key === "A")) {
        ev.preventDefault();
        void applyDecision(currentRow, "accepted");
      } else if (currentRow && (ev.key === "r" || ev.key === "R")) {
        ev.preventDefault();
        void applyDecision(currentRow, "rejected");
      } else if (currentRow && (ev.key === "e" || ev.key === "E")) {
        ev.preventDefault();
        setEditingRowId(currentRow.id);
        setEditDraft(currentRow.new_value);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [applyDecision, dncOpen, editingRowId, isFinal, manualOpen, onSelectElementIds, selectedIdx, visibleRows]);

  async function handleAcceptHighConfidence() {
    if (isFinal || busyRowId) return;
    setError(null);
    const targets = rows.filter((r) => r.status === "pending" && r.confidence >= 0.85);
    let current = [...rows];
    for (const row of targets) {
      setBusyRowId(row.id);
      try {
        const updated = await decideRow(sessionId, row.id, "accepted");
        current = current.map((r) => (r.id === updated.id ? updated : r));
        onRowsUpdated(current);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Bulk accept interrupted.");
        break;
      }
    }
    setBusyRowId(null);
  }

  async function handleAddManual(ev: React.FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    if (!mElement.trim() || !mNew.trim() || !mLocation.trim() || !mReason.trim()) {
      setError("All manual row fields except Current Value are required.");
      return;
    }
    setMSaving(true);
    setError(null);
    try {
      const created = await addManualRow(sessionId, {
        element: mElement.trim(),
        current_value: mCurrent.trim() || "-",
        new_value: mNew.trim(),
        location: mLocation.trim(),
        reason: mReason.trim(),
      });
      onRowsUpdated([...rows, created]);
      setMElement("");
      setMCurrent("");
      setMNew("");
      setMLocation("");
      setMReason("");
      setManualOpen(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add manual row.");
    } finally {
      setMSaving(false);
    }
  }

  async function handleFinalize() {
    if (finalizing || pendingRows.length > 0) return;
    setError(null);
    setFinalizing(true);
    try {
      const { final_version } = await finalizeSession(sessionId);
      onFinalized(final_version);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setError("Every row must be accepted, edited, rejected, or deferred before finalizing.");
      } else {
        setError(err instanceof ApiError ? err.message : "Finalize failed.");
      }
      setFinalizing(false);
    }
  }

  const filterChips: { id: FilterMode; label: string }[] = [
    { id: "all", label: `All (${rows.length})` },
    { id: "pending", label: `Pending (${pendingRows.length})` },
    { id: "accepted", label: `Accepted (${rows.filter((r) => r.status === "accepted").length})` },
    { id: "edited", label: `Edited (${rows.filter((r) => r.status === "edited").length})` },
    { id: "rejected", label: `Rejected (${rows.filter((r) => r.status === "rejected").length})` },
    { id: "attention", label: "Needs Check" },
  ];

  return (
    <div className="space-y-4 animate-panel-enter">
      {(warnings.length > 0 || fallbacks.length > 0) && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-900 space-y-1">
          {warnings.map((w, i) => (
            <p key={i} className="flex items-center gap-1.5">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-700" aria-hidden="true" />
              <span>{w}</span>
            </p>
          ))}
          {fallbacks.length > 0 && (
            <p>
              Demo fixture data used for:{" "}
              <span className="font-mono font-semibold">{fallbacks.join(", ")}</span>
            </p>
          )}
        </div>
      )}

      {error && (
        <div role="status" aria-live="polite" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      {/* Action & Filter Toolbar */}
      <div className="rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-0.5">
            <div className="text-sm font-semibold text-slate-900">
              Review Revision Brief ({rows.length} rows · {pendingRows.length} pending)
            </div>
            <div className="text-xs text-slate-500">
              Shortcuts: <kbd className="rounded border border-slate-300 bg-slate-50 px-1 font-mono">↑</kbd>/
              <kbd className="rounded border border-slate-300 bg-slate-50 px-1 font-mono">↓</kbd> select ·{" "}
              <kbd className="rounded border border-slate-300 bg-slate-50 px-1 font-mono">A</kbd> accept ·{" "}
              <kbd className="rounded border border-slate-300 bg-slate-50 px-1 font-mono">E</kbd> edit ·{" "}
              <kbd className="rounded border border-slate-300 bg-slate-50 px-1 font-mono">R</kbd> reject
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setDncOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 cursor-pointer"
            >
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
              Do-Not-Change ({doNotChange.length})
            </button>

            {!isFinal && (
              <>
                <button
                  type="button"
                  onClick={() => setManualOpen(true)}
                  className="inline-flex items-center gap-1 rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 cursor-pointer"
                >
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  Manual Row
                </button>
                <button
                  type="button"
                  onClick={handleAcceptHighConfidence}
                  disabled={Boolean(busyRowId) || pendingRows.filter((r) => r.confidence >= 0.85).length === 0}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs font-semibold text-emerald-900 hover:bg-emerald-100 disabled:opacity-50 cursor-pointer"
                >
                  <CheckCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  Accept ≥85%
                </button>
                <button
                  type="button"
                  onClick={handleFinalize}
                  disabled={finalizing || pendingRows.length > 0 || rows.length === 0}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-[#0072ce] px-4 py-2 text-xs font-semibold text-white shadow-xs hover:bg-[#005aa3] disabled:opacity-50 cursor-pointer"
                >
                  <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                  {finalizing
                    ? "Finalizing..."
                    : pendingRows.length > 0
                      ? `Finalize (${pendingRows.length} left)`
                      : "Finalize Brief"}
                </button>
              </>
            )}
          </div>
        </div>

        {/* Semantic <search> filter bar */}
        <search className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100">
          <div className="flex flex-wrap gap-1">
            {filterChips.map((chip) => (
              <button
                key={chip.id}
                type="button"
                onClick={() => setFilter(chip.id)}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer ${
                  filter === chip.id
                    ? "bg-slate-900 text-white"
                    : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                }`}
              >
                {chip.label}
              </button>
            ))}
          </div>
          <div className="relative w-full sm:w-56">
            <label htmlFor={searchId} className="sr-only">
              Filter brief rows
            </label>
            <Search className="h-3.5 w-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" aria-hidden="true" />
            <input
              id={searchId}
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter element, panel, ID..."
              className="w-full rounded-lg border border-slate-300 bg-slate-50 pl-8 pr-3 py-1.5 text-xs text-slate-900 placeholder:text-slate-400"
            />
          </div>
        </search>
      </div>

      {/* Six-Column Brief Table */}
      <div
        tabIndex={0}
        role="region"
        aria-labelledby={captionId}
        className="table-wrapper rounded-2xl border border-slate-200/90 bg-white shadow-sm"
      >
        <table className="brief-table text-left text-xs">
          <caption id={captionId} className="sr-only">
            Six-column packaging revision brief
          </caption>
          <thead className="bg-[#0b132b] text-white">
            <tr>
              <th scope="col" className="px-3.5 py-3 font-semibold heading-balance">Element</th>
              <th scope="col" className="px-3.5 py-3 font-semibold heading-balance">Current value</th>
              <th scope="col" className="px-3.5 py-3 font-semibold heading-balance">New value</th>
              <th scope="col" className="px-3.5 py-3 font-semibold heading-balance">Location</th>
              <th scope="col" className="px-3.5 py-3 font-semibold heading-balance">Reason</th>
              <th scope="col" className="px-3.5 py-3 font-semibold heading-balance">Source &amp; Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200">
            {visibleRows.map((row, idx) => {
              const origin = ORIGIN_BADGE[row.origin] ?? ORIGIN_BADGE.implied;
              const chip = confidenceChip(row.confidence);
              const isSelected = idx === selectedIdx;
              const isEditing = editingRowId === row.id;

              return (
                <tr
                  key={row.id}
                  onClick={() => {
                    setSelectedIdx(idx);
                    onSelectElementIds(row.element_ids);
                  }}
                  className={`transition-colors cursor-pointer ${
                    isSelected ? "bg-sky-50/80" : "bg-white hover:bg-slate-50"
                  } ${row.status === "rejected" ? "opacity-60" : ""}`}
                >
                  <td data-label="Element" className="px-3.5 py-3 align-top space-y-1.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-mono font-bold text-slate-900">{row.id}</span>
                      <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${origin.cls}`}>
                        {origin.label}
                      </span>
                      <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${STATUS_BADGE[row.status] ?? STATUS_BADGE.pending}`}>
                        {row.status}
                      </span>
                    </div>
                    <div className="font-semibold text-slate-900">{row.element}</div>
                    <div className="flex flex-wrap gap-1">
                      <span className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${chip.cls}`}>
                        {chip.label}
                      </span>
                      {row.flags.map((f) => (
                        <span key={f} className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                          {f.replace(/_/g, " ")}
                        </span>
                      ))}
                    </div>
                  </td>

                  <td data-label="Current value" className="px-3.5 py-3 align-top text-slate-700 font-mono text-[11px] max-w-[190px] break-words">
                    {row.current_value}
                  </td>

                  <td data-label="New value" className="px-3.5 py-3 align-top text-slate-900 font-medium max-w-[220px] break-words">
                    {isEditing ? (
                      <div className="space-y-2" onClick={(ev) => ev.stopPropagation()}>
                        <textarea
                          rows={2}
                          value={editDraft}
                          onChange={(ev) => setEditDraft(ev.target.value)}
                          aria-label={`Edit new value for ${row.id}`}
                          className="w-full rounded-lg border border-[#0072ce] bg-white p-1.5 text-xs text-slate-900"
                        />
                        <div className="flex gap-1.5">
                          <button
                            type="button"
                            onClick={() => void applyDecision(row, "edited", editDraft)}
                            disabled={!editDraft.trim() || busyRowId === row.id}
                            className="inline-flex items-center gap-1 rounded-md bg-[#0072ce] px-2 py-1 text-[11px] font-semibold text-white cursor-pointer"
                          >
                            <Check className="h-3 w-3" aria-hidden="true" />
                            Save
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingRowId(null)}
                            className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2 py-1 text-[11px] text-slate-700 cursor-pointer"
                          >
                            <X className="h-3 w-3" aria-hidden="true" />
                            Cancel
                          </button>
                        </div>
                      </div>
                    ) : (
                      row.new_value
                    )}
                  </td>

                  <td data-label="Location" className="px-3.5 py-3 align-top text-slate-700">
                    {row.location}
                  </td>

                  <td data-label="Reason" className="px-3.5 py-3 align-top text-slate-600 max-w-[220px]">
                    {row.reason}
                  </td>

                  <td data-label="Source" className="px-3.5 py-3 align-top space-y-2">
                    <div className="text-slate-600 max-w-[180px] break-words">{row.source}</div>
                    {!isFinal && !isEditing && (
                      <div className="flex flex-wrap gap-1" onClick={(ev) => ev.stopPropagation()}>
                        <button
                          type="button"
                          disabled={busyRowId === row.id}
                          onClick={() => void applyDecision(row, "accepted")}
                          className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-2 py-1 text-[11px] font-semibold text-white hover:bg-emerald-700 cursor-pointer"
                        >
                          <Check className="h-3 w-3" aria-hidden="true" />
                          Accept
                        </button>
                        <button
                          type="button"
                          disabled={busyRowId === row.id}
                          onClick={() => {
                            setEditingRowId(row.id);
                            setEditDraft(row.new_value);
                          }}
                          className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2 py-1 text-[11px] font-semibold text-slate-800 hover:bg-slate-100 cursor-pointer"
                        >
                          <Pencil className="h-3 w-3" aria-hidden="true" />
                          Edit
                        </button>
                        <button
                          type="button"
                          disabled={busyRowId === row.id}
                          onClick={() => void applyDecision(row, "rejected")}
                          className="inline-flex items-center gap-1 rounded-md border border-red-300 bg-red-50 px-2 py-1 text-[11px] font-semibold text-red-800 hover:bg-red-100 cursor-pointer"
                        >
                          <X className="h-3 w-3" aria-hidden="true" />
                          Reject
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <DoNotChange
        open={dncOpen}
        groups={doNotChange}
        onClose={() => setDncOpen(false)}
        onHighlightElements={onSelectElementIds}
      />

      {/* Native <dialog> for Adding a Manual Row */}
      <dialog
        ref={manualDialogRef}
        aria-labelledby="manual-row-title"
        onClose={() => setManualOpen(false)}
        className="m-auto w-full max-w-md rounded-2xl border border-slate-200 bg-white p-0 text-slate-900 shadow-2xl"
      >
        <form onSubmit={handleAddManual} className="p-5 space-y-3.5">
          <div className="flex items-center justify-between border-b border-slate-100 pb-3">
            <h1 id="manual-row-title" className="text-base font-semibold text-slate-900">
              Add Manual Brief Row
            </h1>
            <button
              type="button"
              onClick={() => setManualOpen(false)}
              className="rounded-lg p-1 text-slate-500 hover:bg-slate-100 hover:text-slate-800 cursor-pointer"
              aria-label="Close manual row dialog"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          <div>
            <label htmlFor="m-element" className="block text-xs font-medium text-slate-700 mb-1">
              Element *
            </label>
            <input
              id="m-element"
              type="text"
              required
              autoFocus
              value={mElement}
              onChange={(e) => setMElement(e.target.value)}
              placeholder="e.g. Lot / batch code box"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label htmlFor="m-current" className="block text-xs font-medium text-slate-700 mb-1">
              Current value
            </label>
            <input
              id="m-current"
              type="text"
              value={mCurrent}
              onChange={(e) => setMCurrent(e.target.value)}
              placeholder="e.g. Blank white box"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label htmlFor="m-new" className="block text-xs font-medium text-slate-700 mb-1">
              New value *
            </label>
            <input
              id="m-new"
              type="text"
              required
              value={mNew}
              onChange={(e) => setMNew(e.target.value)}
              placeholder="e.g. Shift 5 mm left"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label htmlFor="m-location" className="block text-xs font-medium text-slate-700 mb-1">
              Location *
            </label>
            <input
              id="m-location"
              type="text"
              required
              value={mLocation}
              onChange={(e) => setMLocation(e.target.value)}
              placeholder="e.g. Bottom flap, page 1"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label htmlFor="m-reason" className="block text-xs font-medium text-slate-700 mb-1">
              Reason *
            </label>
            <input
              id="m-reason"
              type="text"
              required
              value={mReason}
              onChange={(e) => setMReason(e.target.value)}
              placeholder="e.g. Clearer legibility near fold line"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setManualOpen(false)}
              className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={mSaving}
              className="rounded-lg bg-[#0072ce] px-4 py-2 text-xs font-semibold text-white hover:bg-[#005aa3] disabled:opacity-60 cursor-pointer"
            >
              {mSaving ? "Adding..." : "Add Row"}
            </button>
          </div>
        </form>
      </dialog>
    </div>
  );
}
