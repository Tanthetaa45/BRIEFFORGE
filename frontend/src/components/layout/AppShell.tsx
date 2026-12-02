"use client";

import {
  CheckCircle2,
  FileUp,
  Layers,
  Loader2,
  RefreshCw,
  WifiOff,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { checkHealth } from "@/lib/api";
import { API_BASE_URL } from "@/lib/config";
import { useSession } from "@/lib/session-context";
import type { WorkflowStepId } from "@/lib/types";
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
      <aside className="border-b border-slate-200 bg-white lg:flex lg:w-64 lg:shrink-0 lg:flex-col lg:border-b-0 lg:border-r">
        <div className="flex items-center justify-between px-5 py-4 lg:border-b lg:border-slate-100">
          <Link href="/" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#0f172a] text-white">
              <Layers className="h-4 w-4" />
            </span>
            <div>
              <p className="text-sm font-semibold tracking-tight text-slate-900">BriefForge</p>
              <p className="text-[11px] text-slate-500">Artwork Change Copilot</p>
            </div>
          </Link>
        </div>

        <div className="hidden flex-1 flex-col justify-between p-4 lg:flex">
          <div className="space-y-5">
            <div>
              <p className="px-2 pb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Workflow
              </p>
              <ul className="space-y-1">
                {WORKFLOW_STEPS.map((step, idx) => {
                  const isCurrent = step.id === activeStep;
                  const isCompleted = idx < activeIndex;
                  const href =
                    step.id === "upload"
                      ? "/"
                      : session && step.id === "analyze"
                        ? `/sessions/${encodeURIComponent(session.sessionId)}`
                        : null;

                  const content = (
                    <div
                      className={`flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium transition-colors ${
                        isCurrent
                          ? "bg-blue-50 text-[#1d4ed8]"
                          : isCompleted
                            ? "text-slate-800 hover:bg-slate-50"
                            : "text-slate-400"
                      }`}
                    >
                      <span
                        className={`flex h-5 w-5 items-center justify-center rounded-full text-[11px] font-semibold ${
                          isCurrent
                            ? "bg-[#1d4ed8] text-white"
                            : isCompleted
                              ? "bg-emerald-600 text-white"
                              : "border border-slate-200 bg-slate-50 text-slate-400"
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
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 space-y-1.5">
                <div className="flex items-center justify-between">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Active Session
                  </p>
                  <FileUp className="h-3.5 w-3.5 text-slate-400" />
                </div>
                <p className="font-mono text-xs font-medium text-slate-900 truncate">
                  {session.sessionId}
                </p>
                <p className="text-[11px] text-slate-500 truncate">
                  {session.isSample ? "Dancing Fish sample" : session.artworkName}
                </p>
                <Link
                  href={`/sessions/${encodeURIComponent(session.sessionId)}`}
                  className="inline-block pt-1 text-[11px] font-medium text-[#1d4ed8] hover:underline"
                >
                  Open workspace →
                </Link>
              </div>
            ) : null}
          </div>

          {/* Backend connectivity indicator */}
          <div className="rounded-lg border border-slate-200 bg-slate-50/80 p-3 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                {health === "checking" ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-slate-500 shrink-0" />
                ) : health === "connected" ? (
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
                ) : (
                  <WifiOff className="h-3.5 w-3.5 text-red-600 shrink-0" />
                )}
                <span className="truncate text-xs font-medium text-slate-700">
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
                className="rounded p-1 text-slate-400 hover:bg-slate-200/70 hover:text-slate-700 cursor-pointer"
              >
                <RefreshCw className="h-3.5 w-3.5" />
              </button>
            </div>
            <p className="truncate font-mono text-[10px] text-slate-500">{API_BASE_URL}</p>
          </div>
        </div>
      </aside>

      {/* Main workspace column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="border-b border-slate-200 bg-white">
          <div className="mx-auto flex w-full max-w-5xl flex-col gap-4 px-5 py-5 sm:px-8">
            <WorkflowStepper activeStep={activeStep} />
            <div className="flex flex-wrap items-end justify-between gap-4 pt-1">
              <div className="space-y-1">
                <h1 className="text-xl font-semibold tracking-tight text-slate-900 sm:text-2xl">
                  {title}
                </h1>
                <p className="text-sm text-slate-600">{subtitle}</p>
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
