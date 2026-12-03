/*
 * WHAT THIS FILE IS FOR
 *   Summary card of what the agent understood: parsed email changes, where each was found, warnings and counts.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Rendered by app/sessions/[sessionId]/page.tsx with the AnalysisSessionState from lib/use-analysis-session.ts.
 *
 * ON THE FRONTEND
 *   The 'what we found' card above the brief: requested changes, locator matches, extraction warnings.
 */
import {
  AlertTriangle,
  FileSearch,
  GitBranch,
  HelpCircle,
  Layers,
  Loader2,
  Mail,
  MapPin,
  RefreshCw,
} from "lucide-react";
import { Alert } from "@/components/ui/Alert";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import type { AnalysisSessionState } from "@/lib/use-analysis-session";
import type { Locator } from "@/lib/types";

interface AnalysisSummaryProps {
  session: AnalysisSessionState;
  onRefreshElements: () => void;
}

function formatConflictKind(kind: string): string {
  return kind.replaceAll("_", " ");
}

export function AnalysisSummary({ session, onRefreshElements }: AnalysisSummaryProps) {
  const locatorByChangeId = new Map<string, Locator>();
  for (const loc of session.locators) {
    locatorByChangeId.set(loc.change_id, loc);
  }

  const extractedCount = session.elementsHydrated
    ? session.elements.length
    : session.extractedElementCount;
  const visionOrOcrCount = session.elements.filter(
    (el) => el.source === "vision" || el.source === "ocr" || el.kind === "graphic",
  ).length;
  const matchedLocatorCount = session.locators.filter((loc) => !loc.not_found).length;
  const notFoundLocatorCount = session.locators.filter((loc) => loc.not_found).length;

  return (
    <div className="space-y-6">
      {/* Live Metric Strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
        <div className="rounded-xl border border-line bg-surface p-3.5 shadow-[var(--shadow-card)]">
          <div className="flex items-center justify-between gap-1 text-ink-subtle">
            <span className="text-[11px] font-semibold uppercase tracking-wider">Elements</span>
            {session.elementsLoading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-accent-text" />
            ) : (
              <Layers className="h-3.5 w-3.5" />
            )}
          </div>
          <p className="mt-1.5 font-mono text-xl font-semibold text-ink">
            {extractedCount !== null ? extractedCount : "—"}
          </p>
          <p className="mt-0.5 truncate text-[11px] text-ink-muted">
            {session.elementsHydrated && visionOrOcrCount > 0
              ? `${visionOrOcrCount} vision/OCR`
              : session.pageSizes.length > 0
                ? `${session.pageSizes.length} page${session.pageSizes.length === 1 ? "" : "s"}`
                : "Pending extract"}
          </p>
        </div>

        <div className="rounded-xl border border-line bg-surface p-3.5 shadow-[var(--shadow-card)]">
          <div className="flex items-center justify-between gap-1 text-ink-subtle">
            <span className="text-[11px] font-semibold uppercase tracking-wider">Changes</span>
            <Mail className="h-3.5 w-3.5" />
          </div>
          <p className="mt-1.5 font-mono text-xl font-semibold text-ink">
            {session.completedStages.includes("parse_email") ? session.changes.length : "—"}
          </p>
          <p className="mt-0.5 truncate text-[11px] text-ink-muted">
            {session.sentences.length > 0
              ? `${session.sentences.length} email sentences`
              : "From request email"}
          </p>
        </div>

        <div className="rounded-xl border border-line bg-surface p-3.5 shadow-[var(--shadow-card)]">
          <div className="flex items-center justify-between gap-1 text-ink-subtle">
            <span className="text-[11px] font-semibold uppercase tracking-wider">Located</span>
            <MapPin className="h-3.5 w-3.5" />
          </div>
          <p className="mt-1.5 font-mono text-xl font-semibold text-ink">
            {session.completedStages.includes("locate") ? matchedLocatorCount : "—"}
          </p>
          <p className="mt-0.5 truncate text-[11px] text-ink-muted">
            {notFoundLocatorCount > 0
              ? `${notFoundLocatorCount} not found`
              : session.completedStages.includes("locate")
                ? `of ${session.locators.length} requests`
                : "Artwork mapping"}
          </p>
        </div>

        <div className="rounded-xl border border-line bg-surface p-3.5 shadow-[var(--shadow-card)]">
          <div className="flex items-center justify-between gap-1 text-ink-subtle">
            <span className="text-[11px] font-semibold uppercase tracking-wider">Implied</span>
            <GitBranch className="h-3.5 w-3.5" />
          </div>
          <p className="mt-1.5 font-mono text-xl font-semibold text-ink">
            {session.completedStages.includes("ripple") ? session.implied.length : "—"}
          </p>
          <p className="mt-0.5 truncate text-[11px] text-ink-muted">Knock-on effects</p>
        </div>

        <div className="col-span-2 rounded-xl border border-line bg-surface p-3.5 shadow-[var(--shadow-card)] sm:col-span-1">
          <div className="flex items-center justify-between gap-1 text-ink-subtle">
            <span className="text-[11px] font-semibold uppercase tracking-wider">Issues</span>
            <AlertTriangle className="h-3.5 w-3.5" />
          </div>
          <p className="mt-1.5 font-mono text-xl font-semibold text-ink">
            {session.completedStages.includes("conflicts")
              ? session.conflicts.length + session.questions.length
              : "—"}
          </p>
          <p className="mt-0.5 truncate text-[11px] text-ink-muted">
            {session.completedStages.includes("conflicts")
              ? `${session.conflicts.length} conflicts · ${session.questions.length} questions`
              : "Conflicts & Q&A"}
          </p>
        </div>
      </div>

      {/* Extraction Warnings */}
      {session.warnings.length > 0 ? (
        <Alert tone="warning" title="Extraction & Artwork Warnings">
          <ul className="mt-1 list-disc space-y-1 pl-4">
            {session.warnings.map((warning, idx) => (
              <li key={`${idx}-${warning}`}>{warning}</li>
            ))}
          </ul>
        </Alert>
      ) : null}

      {/* Sample Fixture Fallbacks */}
      {session.fallbacks.length > 0 ? (
        <Alert tone="info" title="Sample Fixture Fallback Active">
          The following stages used bundled sample fixture data because a pipeline stage or LLM
          provider was unavailable:{" "}
          <span className="font-mono font-medium">{session.fallbacks.join(", ")}</span>.
        </Alert>
      ) : null}

      {/* Parsed Email Changes & Artwork Locations */}
      <Card>
        <CardHeader
          title="Requested Changes & Artwork Locations"
          description="Atomic changes parsed from the product email and matched to extracted artwork elements."
          badge={
            session.completedStages.includes("parse_email") ? (
              <Badge tone="neutral">{session.changes.length}</Badge>
            ) : null
          }
          action={
            session.completedStages.includes("extract") && !session.elementsHydrated ? (
              <Button
                variant="secondary"
                size="sm"
                loading={session.elementsLoading}
                icon={<RefreshCw className="h-3.5 w-3.5" />}
                onClick={onRefreshElements}
              >
                Load Elements
              </Button>
            ) : null
          }
        />

        {session.changes.length === 0 ? (
          <div className="flex items-center gap-2.5 p-6 text-xs text-ink-muted">
            {session.phase === "analyzing" && !session.completedStages.includes("parse_email") ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin text-accent-text shrink-0" />
                <span>Waiting for email parsing stage…</span>
              </>
            ) : (
              <>
                <FileSearch className="h-3.5 w-3.5 text-ink-subtle shrink-0" />
                <span>No email change requests recorded yet.</span>
              </>
            )}
          </div>
        ) : (
          <ul className="divide-y divide-line-muted">
            {session.changes.map((change) => {
              const locator = locatorByChangeId.get(change.id);
              return (
                <li key={change.id} className="space-y-2 px-6 py-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-ink">{change.id}</span>
                      <span className="text-sm font-medium text-ink">
                        {change.target_description}
                      </span>
                      <Badge tone="neutral">{change.theme}</Badge>
                      <Badge tone="accent">{change.action.replaceAll("_", " ")}</Badge>
                    </div>

                    {locator ? (
                      locator.not_found ? (
                        <Badge tone="danger">Not found on artwork</Badge>
                      ) : (
                        <Badge tone="success">
                          {locator.element_ids.length} element
                          {locator.element_ids.length === 1 ? "" : "s"} ({locator.match_method})
                        </Badge>
                      )
                    ) : null}
                  </div>

                  {change.old_value || change.new_value ? (
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      {change.old_value ? (
                        <span className="rounded border border-line bg-surface-secondary px-2 py-0.5 font-mono text-ink-secondary">
                          {change.old_value}
                        </span>
                      ) : null}
                      {change.old_value && change.new_value ? (
                        <span className="text-ink-subtle" aria-hidden="true">
                          →
                        </span>
                      ) : null}
                      {change.new_value ? (
                        <span className="rounded border border-accent-border bg-accent-soft px-2 py-0.5 font-mono text-accent-text">
                          {change.new_value}
                        </span>
                      ) : null}
                    </div>
                  ) : null}

                  <blockquote className="border-l-2 border-line-strong pl-3 text-xs italic text-ink-muted">
                    “{change.source_quote}”
                  </blockquote>

                  {locator && locator.element_ids.length > 0 ? (
                    <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-ink-muted">
                      <span>Matched IDs:</span>
                      {locator.element_ids.map((elId) => (
                        <span
                          key={elId}
                          className="rounded bg-surface-secondary px-1.5 py-0.5 font-mono text-ink-secondary"
                        >
                          {elId}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      {/* Implied / Ripple Changes */}
      {session.completedStages.includes("ripple") ? (
        <Card>
          <CardHeader
            title="Implied & Ripple Changes"
            description="Secondary packaging updates derived from deterministic rules and model suggestions."
            badge={<Badge tone="neutral">{session.implied.length}</Badge>}
          />

          {session.implied.length === 0 ? (
            <div className="p-6 text-xs text-ink-muted">
              No additional implied changes were triggered for this request.
            </div>
          ) : (
            <ul className="divide-y divide-line-muted">
              {session.implied.map((item) => (
                <li key={item.id} className="space-y-1.5 px-6 py-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-ink">{item.id}</span>
                      <span className="text-sm font-medium text-ink">{item.element}</span>
                      <Badge tone={item.origin === "ai_suggested" ? "warning" : "accent"}>
                        {item.origin === "ai_suggested" ? "AI-suggested" : "Implied"}
                      </Badge>
                      {item.informational ? <Badge tone="neutral">Informational</Badge> : null}
                    </div>
                    <span className="font-mono text-[11px] text-ink-subtle">{item.rule_id}</span>
                  </div>

                  <p className="text-xs text-ink-secondary">{item.reason}</p>

                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    {item.current_value ? (
                      <span className="rounded border border-line bg-surface-secondary px-2 py-0.5 font-mono text-ink-secondary">
                        {item.current_value}
                      </span>
                    ) : null}
                    {item.current_value && item.new_value ? (
                      <span className="text-ink-subtle" aria-hidden="true">
                        →
                      </span>
                    ) : null}
                    <span className="rounded border border-accent-border bg-accent-soft px-2 py-0.5 font-mono text-accent-text">
                      {item.new_value}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      ) : null}

      {/* Conflicts & Follow-up Questions Summary (read-only audit outside needs_input) */}
      {session.phase !== "needs_input" &&
      (session.completedStages.includes("conflicts") ||
        session.conflicts.length > 0 ||
        session.questions.length > 0) ? (
        <Card>
          <CardHeader
            title="Conflicts & Follow-Up Questions"
            description="Disagreements and missing details detected across email, artwork, and content sheet."
            badge={
              <Badge tone="neutral">
                {session.conflicts.length} conflicts · {session.questions.length} questions
              </Badge>
            }
          />

          {session.conflicts.length === 0 && session.questions.length === 0 ? (
            <div className="p-6 text-xs text-ink-muted">
              No conflicts or follow-up questions detected.
            </div>
          ) : (
            <div className="space-y-5 p-6">
              {session.conflicts.length > 0 ? (
                <div className="space-y-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                    Conflicts ({session.conflicts.length})
                  </p>
                  <ul className="space-y-2.5">
                    {session.conflicts.map((conflict) => (
                      <li
                        key={conflict.id}
                        className="space-y-2 rounded-lg border border-line bg-surface-secondary p-4"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-xs font-semibold text-ink">
                              {conflict.id}
                            </span>
                            <Badge tone={conflict.blocking ? "warning" : "neutral"}>
                              {formatConflictKind(conflict.kind)}
                            </Badge>
                            {conflict.blocking ? <Badge tone="danger">Blocking</Badge> : null}
                          </div>
                          {session.answers[conflict.id] ? (
                            <Badge tone="success">Resolved</Badge>
                          ) : null}
                        </div>

                        <p className="break-words text-xs leading-relaxed text-ink">
                          {conflict.description}
                        </p>

                        {Object.keys(conflict.evidence).length > 0 ? (
                          <dl className="grid grid-cols-1 gap-2 pt-1 text-xs sm:grid-cols-2">
                            {Object.entries(conflict.evidence).map(([sourceKey, val]) => (
                              <div
                                key={sourceKey}
                                className="min-w-0 rounded border border-line bg-surface px-2.5 py-2"
                              >
                                <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                                  {sourceKey.replaceAll("_", " ")}
                                </dt>
                                <dd className="mt-0.5 break-words text-ink-secondary">{val}</dd>
                              </div>
                            ))}
                          </dl>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {session.questions.length > 0 ? (
                <div className="space-y-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                    Questions ({session.questions.length})
                  </p>
                  <ul className="space-y-2.5">
                    {session.questions.map((question) => (
                      <li
                        key={question.id}
                        className="space-y-1.5 rounded-lg border border-line bg-surface-secondary p-4"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <HelpCircle className="h-3.5 w-3.5 text-accent-text shrink-0" />
                            <span className="font-mono text-xs font-semibold text-ink">
                              {question.id}
                            </span>
                            <span className="text-xs font-semibold text-ink">
                              {question.prompt}
                            </span>
                          </div>
                          {session.answers[question.id] ? (
                            <Badge tone="success">Answered</Badge>
                          ) : (
                            <Badge tone="neutral">{question.answer_type}</Badge>
                          )}
                        </div>

                        <p className="break-words text-xs text-ink-muted">{question.why_we_ask}</p>

                        <p className="break-words text-[11px] text-ink-secondary">
                          <span className="font-medium text-ink">Default:</span>{" "}
                          <span className="font-mono">{question.default}</span>
                        </p>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          )}
        </Card>
      ) : null}
    </div>
  );
}
