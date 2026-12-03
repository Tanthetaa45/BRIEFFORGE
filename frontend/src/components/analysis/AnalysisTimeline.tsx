/*
 * WHAT THIS FILE IS FOR
 *   Step-by-step timeline of the backend graph stages (extract, parse, locate, ripple, reconcile, assemble, verify).
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Fed by the SSE stage frames collected in lib/use-analysis-session.ts; rendered on the session page.
 *
 * ON THE FRONTEND
 *   The live progress list while the brief is being built, with each stage's status.
 */
import {
  AlertCircle,
  CheckCircle2,
  Circle,
  Clock,
  Loader2,
  MinusCircle,
} from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Card, CardHeader } from "@/components/ui/Card";
import type { AnalysisPhase, AnalysisSessionState } from "@/lib/use-analysis-session";
import type { AnalyzeStage } from "@/lib/types";

type StageVisualStatus = "completed" | "running" | "waiting" | "failed" | "skipped" | "pending";

interface PipelineStageDef {
  id: AnalyzeStage;
  label: string;
  description: string;
}

const PIPELINE_STAGES: PipelineStageDef[] = [
  { id: "extract", label: "Extract", description: "Live text, panels, barcodes & Vision/OCR" },
  { id: "parse_email", label: "Parse email", description: "Atomic requests traced to email quotes" },
  { id: "locate", label: "Locate", description: "Map changes to artwork element IDs" },
  { id: "ripple", label: "Ripple", description: "Compute implied knock-on effects" },
  { id: "conflicts", label: "Conflicts", description: "Cross-check email, artwork & content sheet" },
  { id: "ask_user", label: "Ask user", description: "Resolve blocking conflicts & questions" },
  { id: "assemble", label: "Assemble", description: "Draft 6-column brief & Do-Not-Change list" },
  { id: "verify", label: "Verify", description: "Deterministic check against extracted artwork" },
  { id: "review", label: "Review", description: "Human row-by-row approval" },
  { id: "finalize", label: "Finalize", description: "Lock verified revision brief" },
];

const NEXT_STAGE_MAP: Partial<Record<AnalyzeStage, AnalyzeStage>> = {
  extract: "parse_email",
  parse_email: "locate",
  locate: "ripple",
  ripple: "conflicts",
  ask_user: "ripple",
  assemble: "verify",
  verify: "review",
};

function hasUnansweredIssues(session: AnalysisSessionState): boolean {
  const hasUnansweredConflict = session.conflicts.some((c) => !(c.id in session.answers));
  const hasUnansweredQuestion = session.questions.some((q) => !(q.id in session.answers));
  return hasUnansweredConflict || hasUnansweredQuestion;
}

function determineActiveRunningStage(session: AnalysisSessionState): AnalyzeStage | null {
  if (session.phase !== "analyzing") return null;

  const { currentStage, completedStages } = session;
  if (currentStage === "conflicts") {
    return hasUnansweredIssues(session) ? "ask_user" : "assemble";
  }
  if (currentStage === "review") {
    // In `analyzing` phase right after `review`, LangGraph routes back to `ripple` for reassembly.
    return "ripple";
  }
  if (currentStage && NEXT_STAGE_MAP[currentStage]) {
    return NEXT_STAGE_MAP[currentStage] ?? null;
  }

  for (const stage of PIPELINE_STAGES) {
    if (!completedStages.includes(stage.id)) {
      return stage.id;
    }
  }
  return null;
}

function determineFailedStage(
  phase: AnalysisPhase,
  hasPipelineError: boolean,
  completedStages: AnalyzeStage[],
): AnalyzeStage | null {
  if (phase !== "error" || !hasPipelineError) return null;
  for (const stage of PIPELINE_STAGES) {
    if (stage.id === "ask_user") continue;
    if (!completedStages.includes(stage.id)) {
      return stage.id;
    }
  }
  return null;
}

function getStageStatus(
  stageId: AnalyzeStage,
  phase: AnalysisPhase,
  completedSet: ReadonlySet<AnalyzeStage>,
  runningStage: AnalyzeStage | null,
  failedStage: AnalyzeStage | null,
): StageVisualStatus {
  if (stageId === "ask_user" && phase === "needs_input") {
    return "waiting";
  }
  if (stageId === "review" && phase === "in_review") {
    return "waiting";
  }
  if (failedStage === stageId) {
    return "failed";
  }
  if (runningStage === stageId) {
    return "running";
  }
  if (completedSet.has(stageId)) {
    return "completed";
  }
  if (
    stageId === "ask_user" &&
    (completedSet.has("assemble") || phase === "in_review" || phase === "final")
  ) {
    return "skipped";
  }
  return "pending";
}

function getStageMetric(stageId: AnalyzeStage, session: AnalysisSessionState): string | null {
  switch (stageId) {
    case "extract": {
      const count = session.elementsHydrated
        ? session.elements.length
        : session.extractedElementCount;
      return count !== null ? `${count} elements` : null;
    }
    case "parse_email":
      return session.completedStages.includes("parse_email")
        ? `${session.changes.length} changes`
        : null;
    case "locate": {
      if (!session.completedStages.includes("locate")) return null;
      const found = session.locators.filter((loc) => !loc.not_found).length;
      return `${found}/${session.locators.length} matched`;
    }
    case "ripple":
      return session.completedStages.includes("ripple")
        ? `${session.implied.length} implied`
        : null;
    case "conflicts":
      return session.completedStages.includes("conflicts")
        ? `${session.conflicts.length} conflicts · ${session.questions.length} Qs`
        : null;
    case "ask_user": {
      const answered = Object.keys(session.answers).length;
      return answered > 0 ? `${answered} answered` : null;
    }
    case "assemble":
      return session.completedStages.includes("assemble") ? `${session.rows.length} rows` : null;
    case "finalize":
      return session.phase === "final" && session.sessionState
        ? `v${session.sessionState.final_version}`
        : null;
    default:
      return null;
  }
}

interface AnalysisTimelineProps {
  session: AnalysisSessionState;
}

export function AnalysisTimeline({ session }: AnalysisTimelineProps) {
  const completedSet = new Set(session.completedStages);
  const runningStage = determineActiveRunningStage(session);
  const failedStage = determineFailedStage(
    session.phase,
    session.pipelineError !== null,
    session.completedStages,
  );

  const phaseBadge = (() => {
    switch (session.phase) {
      case "loading":
        return <Badge tone="neutral">Loading</Badge>;
      case "analyzing":
        return <Badge tone="accent">Running</Badge>;
      case "needs_input":
        return <Badge tone="warning">Waiting for input</Badge>;
      case "in_review":
        return <Badge tone="success">Ready for review</Badge>;
      case "final":
        return <Badge tone="success">Finalized</Badge>;
      case "error":
        return <Badge tone="danger">Stopped</Badge>;
    }
  })();

  return (
    <Card>
      <CardHeader
        title="Pipeline Progress"
        description="Live LangGraph stages reflected directly from backend SSE and checkpoints."
        badge={phaseBadge}
      />

      <ol className="divide-y divide-line-muted px-5 py-2">
        {PIPELINE_STAGES.map((stage) => {
          const status = getStageStatus(
            stage.id,
            session.phase,
            completedSet,
            runningStage,
            failedStage,
          );
          const metric = getStageMetric(stage.id, session);

          return (
            <li key={stage.id} className="flex items-start gap-3 py-3">
              <span className="mt-0.5 shrink-0" aria-hidden="true">
                {status === "completed" ? (
                  <CheckCircle2 className="h-4 w-4 text-success-icon" />
                ) : status === "running" ? (
                  <Loader2 className="h-4 w-4 animate-spin text-accent-text" />
                ) : status === "waiting" ? (
                  <Clock className="h-4 w-4 text-warning-icon" />
                ) : status === "failed" ? (
                  <AlertCircle className="h-4 w-4 text-error-icon" />
                ) : status === "skipped" ? (
                  <MinusCircle className="h-4 w-4 text-ink-subtle" />
                ) : (
                  <Circle className="h-4 w-4 text-line-strong" />
                )}
              </span>

              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p
                    className={`text-xs font-semibold ${
                      status === "running"
                        ? "text-accent-text"
                        : status === "waiting"
                          ? "text-warning-text"
                          : status === "failed"
                            ? "text-error-text"
                            : status === "completed"
                              ? "text-ink"
                              : "text-ink-muted"
                    }`}
                  >
                    {stage.label}
                  </p>

                  <div className="flex items-center gap-1.5">
                    {metric ? (
                      <span className="font-mono text-[11px] text-ink-muted">{metric}</span>
                    ) : null}
                    {status === "running" ? (
                      <Badge tone="accent">Running</Badge>
                    ) : status === "waiting" ? (
                      <Badge tone="warning">Waiting</Badge>
                    ) : status === "failed" ? (
                      <Badge tone="danger">Failed</Badge>
                    ) : status === "skipped" ? (
                      <Badge tone="neutral">Not needed</Badge>
                    ) : null}
                  </div>
                </div>

                <p className="mt-0.5 text-[11px] leading-relaxed text-ink-muted">
                  {stage.description}
                </p>
              </div>
            </li>
          );
        })}
      </ol>
    </Card>
  );
}
