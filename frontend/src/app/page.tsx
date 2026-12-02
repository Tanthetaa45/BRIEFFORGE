"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Check,
  ChevronRight,
  CircleDot,
  RotateCcw,
  Wifi,
  WifiOff,
} from "lucide-react";
import { ArtworkViewer } from "@/components/ArtworkViewer";
import { BriefTable } from "@/components/BriefTable";
import { CheckStep } from "@/components/CheckStep";
import { ExportStep } from "@/components/ExportStep";
import { UploadStep } from "@/components/UploadStep";
import {
  checkHealth,
  getBrief,
  getSessionElements,
  getSessionState,
} from "@/lib/api";
import { subscribeAnalyzeStream } from "@/lib/sse";
import type {
  ArtworkElement,
  BriefRow,
  Conflict,
  DoNotChange,
  EmailChange,
  Locator,
  PageSize,
  Question,
  Sentence,
  SSEEvent,
} from "@/lib/types";

type Step = 1 | 2 | 3 | 4;

const STEPS: { num: Step; label: string }[] = [
  { num: 1, label: "Upload" },
  { num: 2, label: "Check" },
  { num: 3, label: "Review" },
  { num: 4, label: "Export" },
];

export default function HomePage() {
  const [backendOk, setBackendOk] = useState<boolean | null>(null);
  const [step, setStep] = useState<Step>(1);
  const [sessionId, setSessionId] = useState<string | null>(null);

  const [analyzing, setAnalyzing] = useState(false);
  const [progressPct, setProgressPct] = useState(0);
  const [stagesSeen, setStagesSeen] = useState<string[]>([]);
  const [streamError, setStreamError] = useState<string | null>(null);

  const [elements, setElements] = useState<ArtworkElement[]>([]);
  const [pageSizes, setPageSizes] = useState<PageSize[]>([]);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [fallbacks, setFallbacks] = useState<string[]>([]);
  const [sentences, setSentences] = useState<Sentence[]>([]);
  const [changes, setChanges] = useState<EmailChange[]>([]);
  const [locators, setLocators] = useState<Locator[]>([]);
  const [conflicts, setConflicts] = useState<Conflict[]>([]);
  const [questions, setQuestions] = useState<Question[]>([]);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [rows, setRows] = useState<BriefRow[]>([]);
  const [doNotChange, setDoNotChange] = useState<DoNotChange[]>([]);
  const [finalVersion, setFinalVersion] = useState(0);
  const [selectedElementIds, setSelectedElementIds] = useState<string[]>([]);

  const unsubscribeRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    void checkHealth().then(setBackendOk);
    return () => {
      unsubscribeRef.current?.();
    };
  }, []);

  const syncFromState = useCallback(async (sid: string) => {
    const state = await getSessionState(sid);
    if (state.elements) setElements(state.elements);
    if (state.page_sizes) setPageSizes(state.page_sizes);
    if (state.warnings) setWarnings(state.warnings);
    if (state.fallbacks) setFallbacks(state.fallbacks);
    if (state.sentences) setSentences(state.sentences);
    if (state.changes) setChanges(state.changes);
    if (state.locators) setLocators(state.locators);
    if (state.conflicts) setConflicts(state.conflicts);
    if (state.questions) setQuestions(state.questions);
    if (state.answers) setAnswers(state.answers);
    if (state.rows) setRows(state.rows);
    if (state.do_not_change) setDoNotChange(state.do_not_change);
    if (state.final_version) setFinalVersion(state.final_version);
  }, []);

  const startStream = useCallback(
    (sid: string) => {
      unsubscribeRef.current?.();
      setAnalyzing(true);
      setStreamError(null);

      unsubscribeRef.current = subscribeAnalyzeStream(
        sid,
        (ev: SSEEvent) => {
          const p = ev.payload;
          setStagesSeen((prev) => [...prev, ev.stage]);
          if (Array.isArray(p.fallbacks)) {
            setFallbacks(p.fallbacks as string[]);
          }

          switch (ev.stage) {
            case "extract":
              setProgressPct(15);
              if (Array.isArray(p.warnings)) setWarnings(p.warnings as string[]);
              void getSessionElements(sid).then((elData) => {
                setElements(elData.elements);
                setPageSizes(elData.page_sizes);
                setWarnings(elData.warnings);
              });
              break;
            case "parse_email":
              setProgressPct(30);
              if (Array.isArray(p.sentences)) setSentences(p.sentences as Sentence[]);
              if (Array.isArray(p.changes)) setChanges(p.changes as EmailChange[]);
              break;
            case "locate":
              setProgressPct(45);
              if (Array.isArray(p.locators)) {
                const locs = p.locators as Locator[];
                setLocators(locs);
                const locatedIds = locs.flatMap((l) => l.element_ids);
                if (locatedIds.length > 0) setSelectedElementIds(locatedIds.slice(0, 1));
              }
              break;
            case "ripple":
              setProgressPct(60);
              break;
            case "conflicts":
              setProgressPct(75);
              if (Array.isArray(p.conflicts)) setConflicts(p.conflicts as Conflict[]);
              if (Array.isArray(p.questions)) setQuestions(p.questions as Question[]);
              break;
            case "needs_input":
              setProgressPct(80);
              if (Array.isArray(p.conflicts)) setConflicts(p.conflicts as Conflict[]);
              if (Array.isArray(p.questions)) setQuestions(p.questions as Question[]);
              setAnalyzing(false);
              void syncFromState(sid);
              break;
            case "ask_user":
              setProgressPct(84);
              if (p.answers && typeof p.answers === "object") {
                setAnswers(p.answers as Record<string, string>);
              }
              break;
            case "assemble":
              setProgressPct(90);
              if (Array.isArray(p.rows)) setRows(p.rows as BriefRow[]);
              if (Array.isArray(p.do_not_change)) setDoNotChange(p.do_not_change as DoNotChange[]);
              break;
            case "verify":
              setProgressPct(95);
              if (Array.isArray(p.rows)) setRows(p.rows as BriefRow[]);
              break;
            case "rows_ready":
              setProgressPct(100);
              if (Array.isArray(p.rows)) setRows(p.rows as BriefRow[]);
              if (Array.isArray(p.do_not_change)) setDoNotChange(p.do_not_change as DoNotChange[]);
              setAnalyzing(false);
              void syncFromState(sid).then(() => setStep(3));
              break;
            case "done":
              setAnalyzing(false);
              void syncFromState(sid).then(() => setStep(4));
              break;
            case "error":
              setAnalyzing(false);
              setStreamError(String(p.message ?? "Pipeline failed."));
              break;
            default:
              break;
          }
        },
        (msg) => {
          setAnalyzing(false);
          setStreamError(msg);
        },
      );
    },
    [syncFromState],
  );

  function handleSessionStarted(sid: string) {
    setSessionId(sid);
    setStagesSeen([]);
    setProgressPct(5);
    setElements([]);
    setPageSizes([]);
    setWarnings([]);
    setFallbacks([]);
    setSentences([]);
    setChanges([]);
    setLocators([]);
    setConflicts([]);
    setQuestions([]);
    setAnswers({});
    setRows([]);
    setDoNotChange([]);
    setFinalVersion(0);
    setSelectedElementIds([]);
    setStep(2);
    startStream(sid);
  }

  function handleReset() {
    unsubscribeRef.current?.();
    setSessionId(null);
    setStep(1);
    setAnalyzing(false);
    setStreamError(null);
  }

  const viewerRows: BriefRow[] =
    rows.length > 0
      ? rows
      : locators.map((loc, i) => ({
          id: loc.change_id || `C${i + 1}`,
          origin: "requested",
          theme: "other",
          element: loc.change_id,
          current_value: "",
          new_value: "",
          location: "",
          element_ids: loc.element_ids,
          reason: "",
          source: "",
          rule_id: null,
          match_method: loc.match_method,
          confidence: loc.confidence,
          status: "pending",
          flags: [],
        }));

  return (
    <div className="min-h-screen flex flex-col studio-canvas">
      {/* Studio Top Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/95 backdrop-blur-md">
        <div className="mx-auto max-w-[1480px] px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-4">
          {/* Brand Logo with CMYK Pre-Press Registration Mark */}
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#0b132b] text-white shadow-sm ring-1 ring-slate-900/10 relative">
              <span className="text-sm font-extrabold tracking-tight">BF</span>
              <span className="absolute -bottom-0.5 -right-0.5 grid grid-cols-2 gap-0.5 rounded bg-white p-0.5 shadow-xs" aria-hidden="true">
                <span className="h-1.5 w-1.5 rounded-full bg-cyan-500" />
                <span className="h-1.5 w-1.5 rounded-full bg-pink-500" />
                <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
                <span className="h-1.5 w-1.5 rounded-full bg-slate-900" />
              </span>
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base font-bold tracking-tight text-slate-900">
                  BriefForge
                </h1>
                <span className="rounded-md bg-sky-50 px-2 py-0.5 text-[11px] font-semibold text-[#0057a3] ring-1 ring-sky-200">
                  for Esko
                </span>
              </div>
              <p className="text-xs text-slate-500">
                Pre-press Change Request Studio
              </p>
            </div>
          </div>

          {/* Stepper & Backend Probe */}
          <div className="flex flex-wrap items-center gap-3">
            <nav aria-label="Workflow steps">
              <ol className="flex items-center gap-1 rounded-xl bg-slate-100 p-1 text-xs">
                {STEPS.map((s, idx) => {
                  const active = step === s.num;
                  const done = step > s.num;
                  const canJump =
                    s.num === 1 ||
                    (s.num === 2 && Boolean(sessionId)) ||
                    (s.num === 3 && rows.length > 0) ||
                    (s.num === 4 && finalVersion > 0);
                  return (
                    <li key={s.num} className="flex items-center">
                      <button
                        type="button"
                        disabled={!canJump}
                        aria-current={active ? "step" : undefined}
                        onClick={() => {
                          if (s.num === 1) handleReset();
                          else setStep(s.num);
                        }}
                        className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition-all ${
                          active
                            ? "bg-white text-[#0057a3] shadow-xs ring-1 ring-slate-200"
                            : done
                              ? "text-emerald-800 hover:bg-white/70 cursor-pointer"
                              : canJump
                                ? "text-slate-700 hover:bg-white/70 cursor-pointer"
                                : "text-slate-400 cursor-not-allowed"
                        }`}
                      >
                        {done ? (
                          <Check className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
                        ) : (
                          <CircleDot
                            className={`h-3.5 w-3.5 ${active ? "text-[#0072ce]" : "text-slate-400"}`}
                            aria-hidden="true"
                          />
                        )}
                        <span>
                          {s.num}. {s.label}
                        </span>
                      </button>
                      {idx < STEPS.length - 1 && (
                        <ChevronRight className="h-3.5 w-3.5 text-slate-400 mx-0.5" aria-hidden="true" />
                      )}
                    </li>
                  );
                })}
              </ol>
            </nav>

            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
                backendOk === true
                  ? "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200"
                  : backendOk === false
                    ? "bg-red-50 text-red-800 ring-1 ring-red-200"
                    : "bg-slate-100 text-slate-600"
              }`}
            >
              {backendOk === true ? (
                <Wifi className="h-3.5 w-3.5 text-emerald-600" aria-hidden="true" />
              ) : (
                <WifiOff className="h-3.5 w-3.5 text-red-600" aria-hidden="true" />
              )}
              {backendOk === true
                ? "API Online"
                : backendOk === false
                  ? "API Offline"
                  : "Connecting..."}
            </span>
          </div>
        </div>
      </header>

      {/* Main Workspace */}
      <main className="flex-1 mx-auto w-full max-w-[1480px] px-4 sm:px-6 py-6">
        {streamError && (
          <div
            role="status"
            aria-live="polite"
            className="mb-5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800 flex items-center justify-between gap-3 shadow-xs"
          >
            <span>{streamError}</span>
            {sessionId && (
              <button
                type="button"
                onClick={() => startStream(sessionId)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-semibold text-red-800 hover:bg-red-100 cursor-pointer"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                Retry stream
              </button>
            )}
          </div>
        )}

        {step === 1 && <UploadStep onSessionStarted={handleSessionStarted} />}

        {(step === 2 || step === 3) && sessionId && (
          <div className="grid gap-6 xl:grid-cols-12 items-start">
            <div className={step === 2 ? "xl:col-span-6" : "xl:col-span-7"}>
              {step === 2 ? (
                <CheckStep
                  sessionId={sessionId}
                  analyzing={analyzing}
                  progressPct={progressPct}
                  stagesSeen={stagesSeen}
                  sentences={sentences}
                  changes={changes}
                  conflicts={conflicts}
                  questions={questions}
                  warnings={warnings}
                  fallbacks={fallbacks}
                  existingAnswers={answers}
                  onSelectElementIds={setSelectedElementIds}
                  onContinueToBuild={() => startStream(sessionId)}
                />
              ) : (
                <BriefTable
                  sessionId={sessionId}
                  rows={rows}
                  doNotChange={doNotChange}
                  warnings={warnings}
                  fallbacks={fallbacks}
                  isFinal={finalVersion > 0}
                  onRowsUpdated={(nextRows, nextDnc) => {
                    setRows(nextRows);
                    if (nextDnc) setDoNotChange(nextDnc);
                  }}
                  onRefreshBrief={async () => {
                    const data = await getBrief(sessionId);
                    setRows(data.rows);
                    setDoNotChange(data.do_not_change);
                  }}
                  onSelectElementIds={setSelectedElementIds}
                  onFinalized={(ver) => {
                    setFinalVersion(ver);
                    setStep(4);
                  }}
                />
              )}
            </div>

            <div className={step === 2 ? "xl:col-span-6 sticky top-20" : "xl:col-span-5 sticky top-20"}>
              <ArtworkViewer
                sessionId={sessionId}
                elements={elements}
                pageSizes={pageSizes}
                rows={viewerRows}
                conflicts={conflicts}
                doNotChange={doNotChange}
                selectedElementIds={selectedElementIds}
                onSelectElement={(id) => setSelectedElementIds([id])}
              />
            </div>
          </div>
        )}

        {step === 4 && sessionId && (
          <ExportStep
            sessionId={sessionId}
            finalVersion={finalVersion}
            rows={rows}
            doNotChange={doNotChange}
            onStartNew={handleReset}
          />
        )}
      </main>
    </div>
  );
}
