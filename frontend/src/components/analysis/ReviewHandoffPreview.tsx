/*
 * WHAT THIS FILE IS FOR
 *   Read-only preview of the brief rows and Do-Not-Change list handed over for review.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Takes AnalysisSessionState; currently not imported by any page (superseded by review/BriefReviewWorkspace.tsx).
 *
 * ON THE FRONTEND
 *   Nothing at the moment; kept for a compact preview view.
 */
import { CheckCircle2, Lock, ShieldCheck } from "lucide-react";
import { Alert } from "@/components/ui/Alert";
import { Badge } from "@/components/ui/Badge";
import { Card, CardHeader } from "@/components/ui/Card";
import type { AnalysisSessionState } from "@/lib/use-analysis-session";
import type { RowOrigin, RowStatus } from "@/lib/types";

interface ReviewHandoffPreviewProps {
  session: AnalysisSessionState;
}

function originTone(origin: RowOrigin): "accent" | "warning" | "success" | "neutral" {
  switch (origin) {
    case "requested":
      return "accent";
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

function statusTone(status: RowStatus): "neutral" | "success" | "accent" | "danger" | "warning" {
  switch (status) {
    case "pending":
      return "warning";
    case "accepted":
      return "success";
    case "edited":
      return "accent";
    case "rejected":
      return "danger";
    case "deferred":
      return "neutral";
  }
}

export function ReviewHandoffPreview({ session }: ReviewHandoffPreviewProps) {
  const isFinal = session.phase === "final";
  const pendingCount = session.rows.filter((row) => row.status === "pending").length;
  const finalVersion = session.sessionState?.final_version ?? 0;

  return (
    <div className="space-y-6">
      {isFinal ? (
        <Alert tone="success" title={`Brief finalized (v${finalVersion}) — locked`}>
          All {session.rows.length} brief rows and {session.doNotChange.length} Do-Not-Change
          groups are locked for export.
        </Alert>
      ) : (
        <Alert tone="info" title="Analysis complete — ready for human review (not yet finalized)">
          {session.rows.length} candidate brief row{session.rows.length === 1 ? "" : "s"} and{" "}
          {session.doNotChange.length} Do-Not-Change group
          {session.doNotChange.length === 1 ? "" : "s"} have been assembled and verified against
          extracted artwork.{" "}
          {pendingCount > 0
            ? `${pendingCount} row${pendingCount === 1 ? " is" : "s are"} still pending reviewer approval before finalization.`
            : "Every row has a reviewer decision and is awaiting finalization."}
        </Alert>
      )}

      {/* Brief Rows Preview */}
      <Card>
        <CardHeader
          title={isFinal ? "Finalized Revision Brief" : "Generated Revision Brief Preview"}
          description={
            isFinal
              ? "Locked 6-column brief rows from the finalized session checkpoint."
              : "Read-only preview of assembled brief rows. Full row-by-row accept/edit/reject controls will be enabled in the review workspace."
          }
          badge={
            isFinal ? (
              <Badge tone="success">
                <Lock className="h-3 w-3" />
                Final v{finalVersion}
              </Badge>
            ) : (
              <Badge tone="warning">
                <CheckCircle2 className="h-3 w-3" />
                Draft · {session.rows.length} rows
              </Badge>
            )
          }
        />

        {session.rows.length === 0 ? (
          <div className="p-6 text-xs text-ink-muted">No brief rows were generated.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-line bg-surface-secondary text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                  <th className="px-4 py-3">Element</th>
                  <th className="px-4 py-3">Current Value</th>
                  <th className="px-4 py-3">New Value</th>
                  <th className="px-4 py-3">Location</th>
                  <th className="px-4 py-3">Reason</th>
                  <th className="px-4 py-3">Source &amp; Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line-muted">
                {session.rows.map((row) => (
                  <tr key={row.id} className="align-top">
                    <td className="px-4 py-3">
                      <div className="space-y-1">
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono font-semibold text-ink">{row.id}</span>
                          <Badge tone={originTone(row.origin)}>{originLabel(row.origin)}</Badge>
                        </div>
                        <p className="font-medium text-ink">{row.element}</p>
                      </div>
                    </td>
                    <td className="max-w-[200px] break-words px-4 py-3 font-mono text-[11px] text-ink-secondary">
                      {row.current_value || "—"}
                    </td>
                    <td className="max-w-[200px] break-words px-4 py-3 font-mono text-[11px] font-medium text-accent-text">
                      {row.new_value}
                    </td>
                    <td className="break-words px-4 py-3 text-ink-secondary">
                      {row.location || "—"}
                    </td>
                    <td className="max-w-[240px] break-words px-4 py-3 text-ink-secondary">
                      {row.reason}
                    </td>
                    <td className="max-w-[200px] break-words px-4 py-3">
                      <div className="space-y-1.5">
                        <Badge tone={statusTone(row.status)}>{row.status}</Badge>
                        <p className="text-[11px] text-ink-muted">{row.source}</p>
                        {row.flags.length > 0 ? (
                          <div className="flex flex-wrap gap-1">
                            {row.flags.map((flag) => (
                              <span
                                key={flag}
                                className="rounded bg-surface-secondary px-1.5 py-0.5 font-mono text-[10px] text-ink-muted"
                              >
                                {flag}
                              </span>
                            ))}
                          </div>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Do-Not-Change Preview */}
      <Card>
        <CardHeader
          title="Do-Not-Change Elements"
          description="Protected artwork groups that the designer must leave untouched."
          badge={
            <Badge tone="neutral">
              <ShieldCheck className="h-3 w-3" />
              {session.doNotChange.length} groups
            </Badge>
          }
        />

        {session.doNotChange.length === 0 ? (
          <div className="p-6 text-xs text-ink-muted">No Do-Not-Change groups recorded.</div>
        ) : (
          <div className="grid grid-cols-1 gap-3 p-6 md:grid-cols-2">
            {session.doNotChange.map((group) => (
              <div
                key={group.group}
                className="space-y-2 rounded-lg border border-line bg-surface-secondary p-4"
              >
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-ink">{group.group}</p>
                  <span className="font-mono text-[11px] text-ink-muted">
                    {group.element_ids.length} element{group.element_ids.length === 1 ? "" : "s"}
                  </span>
                </div>
                {group.note ? <p className="text-[11px] text-ink-muted">{group.note}</p> : null}
                {group.items.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {group.items.slice(0, 8).map((item, idx) => (
                      <span
                        key={`${group.group}-${idx}`}
                        className="max-w-full truncate rounded border border-line bg-surface px-2 py-0.5 text-[11px] text-ink-secondary"
                      >
                        {item}
                      </span>
                    ))}
                    {group.items.length > 8 ? (
                      <span className="rounded px-1.5 py-0.5 text-[11px] text-ink-subtle">
                        +{group.items.length - 8} more
                      </span>
                    ) : null}
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
