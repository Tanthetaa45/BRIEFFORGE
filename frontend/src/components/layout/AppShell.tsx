/*
 * WHAT THIS FILE IS FOR
 *   Page frame shared by the dashboard screens: header with back-to-home link, signed-in user and Sign out,
 *   backend health indicator, workflow stepper, theme toggle.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Wraps app/dashboard/page.tsx and the session page (not the landing page); calls GET /health (checkHealth
 *   in lib/api.ts), reads lib/session-context.tsx and features/auth/AuthContext.tsx (user, logout).
 *
 * ON THE FRONTEND
 *   The top bar, the step indicator (Upload -> Analyze & Check -> Review Brief -> Export), the backend status
 *   pill and the account / Sign out controls.
 */
"use client";

import {
  ArrowLeft,
  CheckCircle2,
  FileUp,
  Home,
  Layers,
  Loader2,
  LogOut,
  RefreshCw,
  WifiOff,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { useAuth } from "@/features/auth/AuthContext";
import { checkHealth } from "@/lib/api";
import { API_BASE_URL } from "@/lib/config";
import { useSession } from "@/lib/session-context";
import type { WorkflowStepId } from "@/lib/types";
import { ThemeToggle } from "./ThemeToggle";
import { WORKFLOW_STEPS, WorkflowStepper } from "./WorkflowStepper";

type HealthStatus = "checking" | "connected" | "offline";

interface AppShellProps {
  activeStep: WorkflowStepId;
  title: string;
  subtitle: string;
  headerAction?: ReactNode;
  children: ReactNode;
}

export function AppShell({
  activeStep,
  title,
  subtitle,
  headerAction,
  children,
}: AppShellProps) {
  const router = useRouter();
  const { user, logout } = useAuth();
  const { session } = useSession();
  const [health, setHealth] = useState<HealthStatus>("checking");

  const runHealthCheck = useCallback(async () => {
    setHealth("checking");
    try {
      const res = await checkHealth();
      setHealth(res.status === "ok" ? "connected" : "offline");
    } catch {
      setHealth("offline");
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void runHealthCheck();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [runHealthCheck]);

  const activeIndex = WORKFLOW_STEPS.findIndex((s) => s.id === activeStep);

  return (
    <div className="flex min-h-screen flex-col lg:flex-row">
      {/* Left sidebar */}
      <aside className="border-b border-line bg-surface lg:flex lg:w-64 lg:shrink-0 lg:flex-col lg:border-b-0 lg:border-r">
        <div className="flex items-center justify-between gap-3 px-5 py-4 lg:border-b lg:border-line-muted">
          <Link href="/" className="flex items-center gap-2.5 min-w-0">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-brand-mark-bg text-brand-mark-fg">
              <Layers className="h-4 w-4" />
            </span>
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold tracking-tight text-ink">BriefForge</p>
              <p className="truncate text-[11px] text-ink-muted">Artwork Change Copilot</p>
            </div>
          </Link>

          {/* Compact navigation, theme & sign out for mobile / tablet header */}
          <div className="flex items-center gap-1.5 shrink-0 lg:hidden">
            <Link
              href="/"
              title="Back to Home"
              aria-label="Back to Home"
              className="rounded-lg border border-line bg-surface-secondary p-1.5 text-ink-secondary hover:bg-surface-hover hover:text-ink"
            >
              <Home className="h-3.5 w-3.5" />
            </Link>
            <ThemeToggle variant="compact" />
            {user ? (
              <button
                type="button"
                onClick={() => {
                  void logout().then(() => router.push("/"));
                }}
                title="Sign out"
                aria-label="Sign out"
                className="rounded-lg border border-line bg-surface-secondary p-1.5 text-ink-secondary hover:bg-surface-hover hover:text-ink cursor-pointer"
              >
                <LogOut className="h-3.5 w-3.5" />
              </button>
            ) : null}
          </div>
        </div>

        <div className="hidden flex-1 flex-col justify-between p-4 lg:flex">
          <div className="space-y-5">
            <Link
              href="/"
              className="flex items-center gap-2 rounded-lg border border-line bg-surface-secondary px-2.5 py-2 text-xs font-medium text-ink-secondary transition hover:bg-surface-hover hover:text-ink"
            >
              <ArrowLeft className="h-3.5 w-3.5 text-accent-text" />
              <span>Back to Home</span>
            </Link>
            <div>
              <p className="px-2 pb-2 text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                Workflow
              </p>
              <ul className="space-y-1">
                {WORKFLOW_STEPS.map((step, idx) => {
                  const isCurrent = step.id === activeStep;
                  const isCompleted = idx < activeIndex;
                  const href =
                    step.id === "upload"
                      ? "/dashboard"
                      : session && step.id === "analyze"
                        ? `/sessions/${encodeURIComponent(session.sessionId)}`
                        : null;

                  const content = (
                    <div
                      className={`flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium transition-colors ${
                        isCurrent
                          ? "bg-accent-soft text-accent-text"
                          : isCompleted
                            ? "text-ink hover:bg-surface-hover"
                            : "text-ink-subtle"
                      }`}
                    >
                      <span
                        className={`flex h-5 w-5 items-center justify-center rounded-full text-[11px] font-semibold ${
                          isCurrent
                            ? "bg-accent text-accent-fg"
                            : isCompleted
                              ? "bg-success-solid text-white"
                              : "border border-line bg-surface-secondary text-ink-subtle"
                        }`}
                      >
                        {step.number}
                      </span>
                      <span>{step.label}</span>
                    </div>
                  );

                  return (
                    <li key={step.id}>
                      {href ? <Link href={href}>{content}</Link> : <div>{content}</div>}
                    </li>
                  );
                })}
              </ul>
            </div>

            {session ? (
              <div className="rounded-lg border border-line bg-surface-secondary p-3 space-y-1.5">
                <div className="flex items-center justify-between">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                    Active Session
                  </p>
                  <FileUp className="h-3.5 w-3.5 text-ink-subtle" />
                </div>
                <p className="font-mono text-xs font-medium text-ink truncate">
                  {session.sessionId}
                </p>
                <p className="text-[11px] text-ink-muted truncate">
                  {session.isSample ? "Dancing Fish sample" : session.artworkName}
                </p>
                <Link
                  href={`/sessions/${encodeURIComponent(session.sessionId)}`}
                  className="inline-block pt-1 text-[11px] font-medium text-accent-text hover:underline"
                >
                  Open workspace →
                </Link>
              </div>
            ) : null}
          </div>

          <div className="space-y-3">
            {/* Desktop theme selector */}
            <div className="space-y-1.5">
              <p className="px-1 text-[11px] font-semibold uppercase tracking-wider text-ink-subtle">
                Appearance
              </p>
              <ThemeToggle variant="full" />
            </div>

            {/* Backend connectivity indicator */}
            <div className="rounded-lg border border-line bg-surface-secondary p-3 space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  {health === "checking" ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin text-ink-muted shrink-0" />
                  ) : health === "connected" ? (
                    <CheckCircle2 className="h-3.5 w-3.5 text-success-icon shrink-0" />
                  ) : (
                    <WifiOff className="h-3.5 w-3.5 text-error-icon shrink-0" />
                  )}
                  <span className="truncate text-xs font-medium text-ink-secondary">
                    {health === "checking"
                      ? "Checking backend…"
                      : health === "connected"
                        ? "Backend connected"
                        : "Backend offline"}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => void runHealthCheck()}
                  title="Recheck backend health"
                  aria-label="Recheck backend health"
                  className="rounded p-1 text-ink-subtle hover:bg-surface-hover hover:text-ink cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                </button>
              </div>
              <p className="truncate font-mono text-[10px] text-ink-muted">{API_BASE_URL}</p>
            </div>

            {user ? (
              <div className="rounded-lg border border-line bg-surface-secondary p-3 space-y-2">
                <div className="min-w-0">
                  <p className="truncate text-xs font-medium text-ink">{user.name}</p>
                  <p className="truncate text-[10px] text-ink-muted">{user.email}</p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    void logout().then(() => router.push("/"));
                  }}
                  title="Sign out"
                  aria-label="Sign out"
                  className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs font-medium text-ink-secondary transition hover:border-accent-border hover:bg-surface-hover hover:text-ink cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus"
                >
                  <LogOut className="h-3.5 w-3.5 text-accent-text" />
                  <span>Sign out</span>
                </button>
              </div>
            ) : null}
          </div>
        </div>
      </aside>

      {/* Main workspace column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="border-b border-line bg-surface">
          <div className="mx-auto flex w-full max-w-5xl flex-col gap-4 px-5 py-5 sm:px-8">
            <WorkflowStepper activeStep={activeStep} />
            <div className="flex flex-wrap items-end justify-between gap-4 pt-1">
              <div className="space-y-1">
                <h1 className="text-xl font-semibold tracking-tight text-ink sm:text-2xl">
                  {title}
                </h1>
                <p className="text-sm text-ink-secondary">{subtitle}</p>
              </div>
              {headerAction ? <div className="shrink-0">{headerAction}</div> : null}
            </div>
          </div>
        </header>

        <main className="mx-auto w-full max-w-5xl flex-1 px-5 py-6 sm:px-8 sm:py-8">
          {children}
        </main>
      </div>
    </div>
  );
}
