/*
 * WHAT THIS FILE IS FOR
 *   Session route `/sessions/{id}`: the whole revision workflow for one job, on one page. Wrapped in
 *   ProtectedRoute (features/auth): requires Google sign-in unless NEXT_PUBLIC_AUTH_BYPASS=true.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   useAnalysisSession (lib/use-analysis-session.ts) streams GET /sessions/{id}/analyze (SSE) and loads state/elements;
 *   the page then shows AnalysisTimeline + AnalysisSummary, ResolutionPanel (questions), ArtworkInspectionSection
 *   (artwork + elements), and BriefReviewWorkspace (rows, Do-Not-Change, finalise, exports).
 *
 * ON THE FRONTEND
 *   Live analysis progress, the clarifying questions, the artwork viewer, and the editable six-column brief.
 */
"use client";

import {
  ArrowLeft,
  Loader2,
  Radio,
  RefreshCw,
  RotateCcw,
  WifiOff,
} from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Suspense, useRef } from "react";
import { AnalysisSummary } from "@/components/analysis/AnalysisSummary";
import { AnalysisTimeline } from "@/components/analysis/AnalysisTimeline";
import { ResolutionPanel } from "@/components/analysis/ResolutionPanel";
import { ArtworkInspectionSection } from "@/components/artwork/ArtworkInspectionSection";
import type { ArtworkInspectionHandle } from "@/components/artwork/ArtworkInspectionSection";
import { BriefReviewWorkspace } from "@/components/review/BriefReviewWorkspace";
import { AppShell } from "@/components/layout/AppShell";
import { Alert } from "@/components/ui/Alert";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { ProtectedRoute } from "@/features/auth/ProtectedRoute";
import { useSession } from "@/lib/session-context";
import { useAnalysisSession } from "@/lib/use-analysis-session";
import type { AnalysisPhase, StreamConnectionState } from "@/lib/use-analysis-session";
import type { WorkflowStepId } from "@/lib/types";

function shellStepForPhase(phase: AnalysisPhase): WorkflowStepId {
  switch (phase) {
    case "in_review":
      return "review";
    case "final":
      return "export";
    default:
      return "analyze";
  }
}

function shellCopyForPhase(phase: AnalysisPhase): { title: string; subtitle: string } {
  switch (phase) {
    case "loading":
      return {
        title: "Loading Analysis Session",
        subtitle: "Fetching the latest checkpointed state from the FastAPI backend.",
      };
    case "analyzing":
      return {
        title: "Live Artwork Analysis",
        subtitle:
          "Streaming extraction, email parsing, element matching, ripple rules, and conflict checks.",
      };
    case "needs_input":
      return {
        title: "Input Needed to Continue",
        subtitle:
          "Analysis paused at conflicts and follow-up questions before assembling the final brief.",
      };
    case "in_review":
      return {
        title: "Ready for Brief Review",
        subtitle:
          "Candidate brief rows and Do-Not-Change groups are assembled and awaiting human approval.",
      };
    case "final":
      return {
        title: "Brief Finalized",
        subtitle: "This revision brief is locked and ready for designer deliverables.",
      };
    case "error":
      return {
        title: "Analysis Attention Required",
        subtitle: "Review the backend or connection details below before continuing.",
      };
  }
}

function ConnectionStatusBadge({
  phase,
  connection,
}: {
  phase: AnalysisPhase;
  connection: StreamConnectionState;
}) {
  if (connection === "open") {
    return (
      <Badge tone="success">
        <Radio className="h-3 w-3" />
        Live stream
      </Badge>
    );
  }
  if (connection === "connecting") {
    return (
      <Badge tone="accent">
        <Loader2 className="h-3 w-3 animate-spin" />
        Connecting stream
      </Badge>
    );
  }
  if (connection === "reconnecting") {
    return (
      <Badge tone="warning">
        <Loader2 className="h-3 w-3 animate-spin" />
        Reconnecting stream
      </Badge>
    );
  }
  if (phase === "analyzing" && connection === "closed") {
    return (
      <Badge tone="danger">
        <WifiOff className="h-3 w-3" />
        Stream disconnected
      </Badge>
    );
  }
  if (phase === "needs_input") {
    return <Badge tone="warning">Paused for input</Badge>;
  }
  if (phase === "in_review") {
    return <Badge tone="success">Checkpoint hydrated</Badge>;
  }
  if (phase === "final") {
    return <Badge tone="success">Locked</Badge>;
  }
  return null;
}

function SessionAnalysisContent() {
  const router = useRouter();
  const params = useParams<{ sessionId: string }>();
  const sessionId = params.sessionId;
  const { session: activeMeta } = useSession();
  const analysis = useAnalysisSession(sessionId);
  const artworkRef = useRef<ArtworkInspectionHandle>(null);

  const matchedMeta = activeMeta?.sessionId === sessionId ? activeMeta : null;
  const { title, subtitle } = shellCopyForPhase(analysis.phase);
  const canReconnectTransport =
    analysis.phase === "analyzing" && analysis.connection === "closed";
  const canRefreshState =
    !analysis.pipelineError &&
    (analysis.phase === "needs_input" ||
      analysis.phase === "in_review" ||
      analysis.phase === "final");

  return (
    <AppShell
      activeStep={shellStepForPhase(analysis.phase)}
      title={title}
      subtitle={subtitle}
      headerAction={
        <div className="flex flex-wrap items-center gap-2">
          {canRefreshState ? (
            <Button
              variant="secondary"
              size="sm"
              icon={<RefreshCw className="h-3.5 w-3.5" />}
              onClick={analysis.reload}
            >
              Refresh
            </Button>
          ) : null}
          <Button
            variant="secondary"
            size="sm"
            icon={<ArrowLeft className="h-3.5 w-3.5" />}
            onClick={() => {
              if (window.history.length > 1) {
                router.back();
              } else {
                router.push("/dashboard");
              }
            }}
          >
            Back
          </Button>
          <Link href="/dashboard">
            <Button variant="secondary" size="sm">
              New Request
            </Button>
          </Link>
        </div>
      }
    >
      <div className="space-y-6">
        {/* Session Metadata Bar */}
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-4 px-5 py-3.5">
            <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-xs">
              <div>
                <span className="text-ink-subtle">Session </span>
                <span className="font-mono font-semibold text-ink">{sessionId}</span>
              </div>
              <div className="truncate">
                <span className="text-ink-subtle">Artwork </span>
                <span className="font-medium text-ink">
                  {matchedMeta
                    ? matchedMeta.artworkName
                    : analysis.sessionState?.is_sample
                      ? "Dancing Fish sample"
                      : "Uploaded artwork PDF"}
                </span>
              </div>
              {analysis.sessionState ? (
                <div>
                  <span className="text-ink-subtle">Backend status </span>
                  <span className="font-mono font-medium text-ink-secondary">
                    {analysis.sessionState.status}
                  </span>
                </div>
              ) : null}
            </div>

            <ConnectionStatusBadge phase={analysis.phase} connection={analysis.connection} />
          </div>
        </Card>

        {/* Initial Loading */}
        {analysis.phase === "loading" ? (
          <Card>
            <div className="flex items-center gap-3 p-6 text-sm text-ink-secondary">
              <Loader2 className="h-4 w-4 animate-spin text-accent-text shrink-0" />
              <span>Loading session state and checking checkpoint progress…</span>
            </div>
          </Card>
        ) : null}

        {/* Distinct Error & Transport Banners */}
        {analysis.pipelineError ? (
          <Alert tone="error" title="Analysis pipeline stopped">
            <p>{analysis.pipelineError.message}</p>
            <p className="mt-1 text-[11px] opacity-85">
              This is a backend pipeline error. The analysis stream was stopped and not restarted
              automatically.
            </p>
          </Alert>
        ) : null}

        {analysis.transportError ? (
          <Alert
            tone="warning"
            title={
              analysis.connection === "reconnecting"
                ? "Stream connection interrupted — reconnecting"
                : "Analysis stream disconnected"
            }
            action={
              canReconnectTransport ? (
                <Button
                  variant="secondary"
                  size="sm"
                  icon={<RotateCcw className="h-3.5 w-3.5" />}
                  onClick={analysis.reconnectStream}
                >
                  Reconnect Stream
                </Button>
              ) : undefined
            }
          >
            {analysis.transportError.message}
          </Alert>
        ) : null}

        {analysis.apiError ? (
          <Alert
            tone="error"
            title={
              analysis.apiError.status > 0
                ? `Backend request failed (HTTP ${analysis.apiError.status})`
                : "Unable to reach backend"
            }
            action={
              analysis.apiErrorSource === "elements" ? (
                <Button
                  variant="secondary"
                  size="sm"
                  icon={<RefreshCw className="h-3.5 w-3.5" />}
                  onClick={() => void analysis.refreshElements()}
                >
                  Retry Elements
                </Button>
              ) : !analysis.pipelineError ? (
                <Button
                  variant="secondary"
                  size="sm"
                  icon={<RefreshCw className="h-3.5 w-3.5" />}
                  onClick={analysis.reload}
                >
                  Retry
                </Button>
              ) : undefined
            }
          >
            {analysis.apiError.message}
          </Alert>
        ) : null}

        {analysis.parseErrors.length > 0 || analysis.unknownStages.length > 0 ? (
          <Alert tone="warning" title="Stream protocol notices">
            {analysis.parseErrors.length > 0 ? (
              <p>
                Ignored {analysis.parseErrors.length} malformed stream frame
                {analysis.parseErrors.length === 1 ? "" : "s"}.
              </p>
            ) : null}
            {analysis.unknownStages.length > 0 ? (
              <p>
                Observed unrecognized stage
                {analysis.unknownStages.length === 1 ? "" : "s"}:{" "}
                <span className="font-mono">
                  {analysis.unknownStages.map((s) => s.stage).join(", ")}
                </span>
                .
              </p>
            ) : null}
          </Alert>
        ) : null}

        {/* Active / Hydrated Workspace */}
        {analysis.phase !== "loading" && (analysis.sessionState || analysis.pipelineError) ? (
          <>
            {analysis.phase === "needs_input" ? (
              <ResolutionPanel
                key={`${analysis.sessionId}:resolution`}
                session={analysis}
                onSubmitAnswers={analysis.submitAnswers}
              />
            ) : null}

            {/* Interactive Brief Review Workspace when in_review or final */}
            {analysis.phase === "in_review" || analysis.phase === "final" ? (
              <BriefReviewWorkspace
                key={`${analysis.sessionId}:review`}
                session={analysis}
                onDecideRow={analysis.decideRow}
                onAddManualRow={analysis.addManualRow}
                onAddDoNotChangeGroup={analysis.addDoNotChangeGroup}
                onUpdateDoNotChangeGroup={analysis.updateDoNotChangeGroup}
                onDeleteDoNotChangeGroup={analysis.deleteDoNotChangeGroup}
                onFinalize={analysis.finalizeBrief}
                onInspectElement={(elementId) => artworkRef.current?.focusElement(elementId)}
              />
            ) : null}

            {/* Interactive Artwork Viewer & Element Inspector */}
            <ArtworkInspectionSection
              ref={artworkRef}
              key={analysis.sessionId}
              session={analysis}
              onRefreshElements={() => void analysis.refreshElements()}
            />

            {/* Main 2-column Analysis Workspace */}
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
              <div className="lg:col-span-4">
                <AnalysisTimeline session={analysis} />
              </div>
              <div className="lg:col-span-8">
                <AnalysisSummary
                  session={analysis}
                  onRefreshElements={() => void analysis.refreshElements()}
                />
              </div>
            </div>
          </>
        ) : null}
      </div>
    </AppShell>
  );
}

export default function SessionAnalysisPage() {
  return (
    <ProtectedRoute>
      <Suspense
        fallback={
          <div className="flex min-h-screen items-center justify-center bg-app text-sm text-ink-secondary">
            Loading session workspace…
          </div>
        }
      >
        <SessionAnalysisContent />
      </Suspense>
    </ProtectedRoute>
  );
}
