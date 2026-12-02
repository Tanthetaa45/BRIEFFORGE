"use client";

import { ArrowLeft, CheckCircle2, Loader2, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { ApiError, getSessionState } from "@/lib/api";
import { useSession } from "@/lib/session-context";
import type { SessionState } from "@/lib/types";
import { AppShell } from "@/components/layout/AppShell";
import { Alert } from "@/components/ui/Alert";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";

function SessionAnalysisContent() {
  const params = useParams<{ sessionId: string }>();
  const sessionId = params.sessionId;
  const { session } = useSession();

  const [state, setState] = useState<SessionState | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchState = useCallback(async () => {
    try {
      const data = await getSessionState(sessionId);
      setState(data);
      setError(null);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Unable to load session state.");
      }
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  useEffect(() => {
    let active = true;
    getSessionState(sessionId)
      .then((data) => {
        if (!active) return;
        setState(data);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError) {
          setError(err.message);
        } else {
          setError("Unable to load session state.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [sessionId]);

  const handleRetry = () => {
    setLoading(true);
    setError(null);
    void fetchState();
  };

  const matchedMeta = session?.sessionId === sessionId ? session : null;

  return (
    <AppShell
      activeStep="analyze"
      title="Session Created"
      subtitle="The change request is registered on the backend and ready for live analysis."
      headerAction={
        <Link href="/">
          <Button variant="secondary" size="sm" icon={<ArrowLeft className="h-3.5 w-3.5" />}>
            New Request
          </Button>
        </Link>
      }
    >
      <div className="space-y-6">
        {loading ? (
          <Card>
            <div className="flex items-center gap-3 p-6 text-sm text-ink-secondary">
              <Loader2 className="h-4 w-4 animate-spin text-accent-text" />
              <span>Loading session state from backend…</span>
            </div>
          </Card>
        ) : error ? (
          <Alert
            tone="error"
            title="Could not load session"
            action={
              <Button
                variant="secondary"
                size="sm"
                icon={<RefreshCw className="h-3.5 w-3.5" />}
                onClick={handleRetry}
              >
                Retry
              </Button>
            }
          >
            {error}
          </Alert>
        ) : state ? (
          <>
            <Alert tone="success" title="Session registered on FastAPI backend">
              Session <span className="font-mono font-semibold">{state.session_id}</span> is stored
              in SQLite with status <span className="font-mono font-semibold">{state.status}</span>.
            </Alert>

            <Card>
              <CardHeader
                title="Registered Session Summary"
                description="Live state retrieved from GET /sessions/{session_id}/state."
                badge={
                  <Badge tone="accent">
                    <CheckCircle2 className="h-3 w-3" />
                    {state.status}
                  </Badge>
                }
              />
              <dl className="grid grid-cols-1 gap-4 p-6 text-sm sm:grid-cols-3">
                <div className="rounded-lg border border-line-muted bg-surface-secondary p-3.5">
                  <dt className="text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                    Session ID
                  </dt>
                  <dd className="mt-1 font-mono text-sm font-medium text-ink">
                    {state.session_id}
                  </dd>
                </div>
                <div className="rounded-lg border border-line-muted bg-surface-secondary p-3.5">
                  <dt className="text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                    Workflow Status
                  </dt>
                  <dd className="mt-1 font-mono text-sm font-medium text-ink">
                    {state.status}
                  </dd>
                </div>
                <div className="rounded-lg border border-line-muted bg-surface-secondary p-3.5">
                  <dt className="text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                    Source Artwork
                  </dt>
                  <dd className="mt-1 truncate text-sm font-medium text-ink">
                    {matchedMeta
                      ? matchedMeta.artworkName
                      : state.is_sample
                        ? "Dancing Fish sample"
                        : "Uploaded artwork PDF"}
                  </dd>
                </div>
              </dl>
            </Card>

            <Alert tone="info" title="Next phase: Live SSE Analysis & Artwork Viewer">
              Phase 2 will connect this workspace to{" "}
              <span className="font-mono">GET /sessions/{state.session_id}/analyze</span>, the
              interactive PDF page viewer, and the Conflicts &amp; Questions tabs.
            </Alert>
          </>
        ) : null}
      </div>
    </AppShell>
  );
}

export default function SessionAnalysisPlaceholderPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-app text-sm text-ink-secondary">
          Loading session workspace…
        </div>
      }
    >
      <SessionAnalysisContent />
    </Suspense>
  );
}
