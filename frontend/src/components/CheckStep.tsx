"use client";

import { useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  HelpCircle,
  Loader2,
  MapPin,
  MessageSquareText,
  PauseCircle,
  Sparkles,
} from "lucide-react";
import { ApiError, submitAnswers } from "@/lib/api";
import type { Conflict, EmailChange, Question, Sentence } from "@/lib/types";

interface CheckStepProps {
  sessionId: string;
  analyzing: boolean;
  progressPct: number;
  stagesSeen: string[];
  sentences: Sentence[];
  changes: EmailChange[];
  conflicts: Conflict[];
  questions: Question[];
  warnings: string[];
  fallbacks: string[];
  existingAnswers: Record<string, string>;
  onSelectElementIds: (ids: string[]) => void;
  onContinueToBuild: () => void;
}

type CheckTab = "changes" | "conflicts" | "questions";

const PIPELINE_STAGES = [
  { key: "extract", label: "Extract PDF" },
  { key: "parse_email", label: "Parse Email" },
  { key: "locate", label: "Locate" },
  { key: "ripple", label: "Ripple Engine" },
  { key: "conflicts", label: "Reconcile" },
];

export function CheckStep({
  sessionId,
  analyzing,
  progressPct,
  stagesSeen,
  sentences,
  changes,
  conflicts,
  questions,
  warnings,
  fallbacks,
  existingAnswers,
  onSelectElementIds,
  onContinueToBuild,
}: CheckStepProps) {
  const [userTab, setUserTab] = useState<CheckTab | null>(null);
  const [draftAnswers, setDraftAnswers] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const answers = useMemo(() => {
    const merged: Record<string, string> = {};
    for (const q of questions) {
      merged[q.id] = draftAnswers[q.id] ?? existingAnswers[q.id] ?? q.default;
    }
    for (const c of conflicts) {
      merged[c.id] = draftAnswers[c.id] ?? existingAnswers[c.id] ?? c.default_option;
    }
    return merged;
  }, [conflicts, draftAnswers, existingAnswers, questions]);

  const activeTab: CheckTab =
    userTab ??
    (analyzing && questions.length === 0 && conflicts.length === 0
      ? "changes"
      : conflicts.length > 0
        ? "conflicts"
        : questions.length > 0
          ? "questions"
          : "changes");

  const tabOrder: CheckTab[] = ["changes", "conflicts", "questions"];

  function handleTabKeyDown(ev: React.KeyboardEvent<HTMLDivElement>) {
    const idx = tabOrder.indexOf(activeTab);
    if (ev.key === "ArrowRight") {
      ev.preventDefault();
      setUserTab(tabOrder[(idx + 1) % tabOrder.length]);
    } else if (ev.key === "ArrowLeft") {
      ev.preventDefault();
      setUserTab(tabOrder[(idx - 1 + tabOrder.length) % tabOrder.length]);
    }
  }

  async function handleSubmit(useDefaultsOnly: boolean) {
    if (submitting || analyzing) return;
    setError(null);
    setSubmitting(true);
    try {
      await submitAnswers(sessionId, useDefaultsOnly ? {} : answers);
      onContinueToBuild();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not submit answers.");
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-4 animate-panel-enter">
      {/* Live SSE Pipeline Progress Card */}
      <div className="rounded-2xl border border-slate-200/90 bg-white p-5 shadow-sm space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            {analyzing ? (
              <Loader2 className="h-4 w-4 text-[#0072ce] animate-spin-safe" aria-hidden="true" />
            ) : (
              <PauseCircle className="h-4 w-4 text-amber-600" aria-hidden="true" />
            )}
            <span className="text-sm font-semibold text-slate-900">
              {analyzing
                ? "Running LangGraph packaging analysis..."
                : "Paused for human input — confirm conflicts & questions"}
            </span>
          </div>
          <span className="rounded-full bg-sky-50 px-2.5 py-0.5 font-mono text-xs font-bold text-[#0057a3] ring-1 ring-sky-200">
            {progressPct}%
          </span>
        </div>

        <div className="h-2 w-full rounded-full bg-slate-100 overflow-hidden">
          <div
            className="h-full bg-[#0072ce] transition-all duration-300"
            style={{ width: `${progressPct}%` }}
          />
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
          {PIPELINE_STAGES.map((st) => {
            const done = stagesSeen.includes(st.key);
            return (
              <div
                key={st.key}
                className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
                  done
                    ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                    : "border-slate-200 bg-slate-50 text-slate-500"
                }`}
              >
                <CheckCircle2
                  className={`h-3.5 w-3.5 shrink-0 ${done ? "text-emerald-600" : "text-slate-300"}`}
                  aria-hidden="true"
                />
                <span className="truncate">{st.label}</span>
              </div>
            );
          })}
        </div>
      </div>

      {/* Warnings / Fallbacks Banner */}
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
              Sample fixture stand-in active for:{" "}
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

      {/* Accessible Tabs: Changes / Conflicts / Questions */}
      <div className="rounded-2xl border border-slate-200/90 bg-white shadow-sm overflow-hidden">
        <div
          role="tablist"
          aria-label="Analysis check sections"
          onKeyDown={handleTabKeyDown}
          className="flex border-b border-slate-200 overflow-x-auto bg-slate-50/80 px-2"
        >
          <button
            type="button"
            role="tab"
            id="tab-changes"
            aria-selected={activeTab === "changes"}
            onClick={() => setUserTab("changes")}
            className="flex-none inline-flex items-center gap-1.5 px-4 py-3 text-sm font-semibold text-slate-700 hover:text-slate-900 cursor-pointer"
          >
            <MessageSquareText className="h-4 w-4" aria-hidden="true" />
            Changes ({changes.length})
          </button>
          <button
            type="button"
            role="tab"
            id="tab-conflicts"
            aria-selected={activeTab === "conflicts"}
            onClick={() => setUserTab("conflicts")}
            className="flex-none inline-flex items-center gap-1.5 px-4 py-3 text-sm font-semibold text-slate-700 hover:text-slate-900 cursor-pointer"
          >
            <AlertTriangle className="h-4 w-4 text-red-600" aria-hidden="true" />
            Conflicts ({conflicts.length})
          </button>
          <button
            type="button"
            role="tab"
            id="tab-questions"
            aria-selected={activeTab === "questions"}
            onClick={() => setUserTab("questions")}
            className="flex-none inline-flex items-center gap-1.5 px-4 py-3 text-sm font-semibold text-slate-700 hover:text-slate-900 cursor-pointer"
          >
            <HelpCircle className="h-4 w-4 text-[#0072ce]" aria-hidden="true" />
            Questions ({questions.length})
          </button>
        </div>

        {/* Changes Panel */}
        <div
          role="tabpanel"
          aria-labelledby="tab-changes"
          tabIndex={0}
          hidden={activeTab !== "changes"}
        >
          <div className="p-5 space-y-3">
            {changes.length === 0 ? (
              <p className="text-sm text-slate-500">Extracting atomic changes from email...</p>
            ) : (
              changes.map((c) => {
                const sent = sentences.find((s) => c.source_sentence_ids.includes(s.id));
                return (
                  <div key={c.id} className="rounded-xl border border-slate-200 bg-slate-50/50 p-4 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="rounded-md bg-emerald-600 px-2 py-0.5 font-mono text-xs font-bold text-white">
                          {c.id}
                        </span>
                        <span className="text-sm font-semibold text-slate-900">
                          {c.target_description}
                        </span>
                      </div>
                      <span className="rounded-full bg-white border border-slate-200 px-2.5 py-0.5 text-[11px] font-medium text-slate-600">
                        {c.theme} · {c.action}
                      </span>
                    </div>
                    <p className="text-xs text-slate-600">
                      Verbatim quote: <span className="italic text-slate-800">&ldquo;{c.source_quote}&rdquo;</span>
                      {sent ? ` (${sent.id})` : ""}
                    </p>
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* Conflicts Panel */}
        <div
          role="tabpanel"
          aria-labelledby="tab-conflicts"
          tabIndex={0}
          hidden={activeTab !== "conflicts"}
        >
          <div className="p-5 space-y-4">
            {conflicts.length === 0 ? (
              <p className="text-sm text-slate-500">No conflicts detected between email, artwork, and content sheet.</p>
            ) : (
              conflicts.map((k) => (
                <div
                  key={k.id}
                  className="rounded-xl border border-red-200 bg-red-50/40 p-4 space-y-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-start gap-2">
                      <span className="shrink-0 rounded-md bg-red-600 px-2 py-0.5 font-mono text-xs font-bold text-white">
                        {k.id}
                      </span>
                      <span className="text-sm font-semibold text-slate-900">{k.description}</span>
                    </div>
                    {k.element_ids.length > 0 && (
                      <button
                        type="button"
                        onClick={() => onSelectElementIds(k.element_ids)}
                        className="shrink-0 inline-flex items-center gap-1 text-xs font-semibold text-[#0057a3] hover:underline cursor-pointer"
                      >
                        <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                        Locate
                      </button>
                    )}
                  </div>

                  {/* Evidence cards */}
                  <div className="grid gap-2.5 sm:grid-cols-2 text-xs">
                    {Object.entries(k.evidence).map(([src, val]) => (
                      <div key={src} className="rounded-lg border border-slate-200 bg-white p-3 shadow-2xs">
                        <div className="font-bold uppercase tracking-wider text-[10px] text-slate-500">
                          {src.replace(/_/g, " ")} says
                        </div>
                        <div className="mt-1 text-slate-900 font-medium">{val}</div>
                      </div>
                    ))}
                  </div>

                  {k.options.length > 0 && (
                    <fieldset className="space-y-1.5">
                      <legend className="text-xs font-semibold text-slate-700 mb-1">
                        Choose resolution
                      </legend>
                      {k.options.map((opt) => {
                        const selected = (answers[k.id] ?? k.default_option) === opt;
                        return (
                          <label
                            key={opt}
                            className={`flex items-start gap-2.5 rounded-lg border px-3 py-2 text-xs cursor-pointer transition-colors ${
                              selected
                                ? "border-[#0072ce] bg-sky-50/70 text-slate-900 font-medium"
                                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                            }`}
                          >
                            <input
                              type="radio"
                              name={`conflict-${k.id}`}
                              value={opt}
                              checked={selected}
                              onChange={() => setDraftAnswers((prev) => ({ ...prev, [k.id]: opt }))}
                              className="mt-0.5 accent-[#0072ce]"
                            />
                            <span>
                              {opt}
                              {opt === k.default_option && (
                                <span className="ml-2 rounded bg-sky-100 px-1.5 py-0.5 text-[10px] font-semibold text-[#0057a3]">
                                  Default
                                </span>
                              )}
                            </span>
                          </label>
                        );
                      })}
                    </fieldset>
                  )}
                </div>
              ))
            )}
          </div>
        </div>

        {/* Questions Panel */}
        <div
          role="tabpanel"
          aria-labelledby="tab-questions"
          tabIndex={0}
          hidden={activeTab !== "questions"}
        >
          <div className="p-5 space-y-4">
            {questions.length === 0 ? (
              <p className="text-sm text-slate-500">
                {analyzing ? "Checking if clarifying questions are needed..." : "No follow-up questions required."}
              </p>
            ) : (
              questions.map((q) => (
                <div key={q.id} className="rounded-xl border border-slate-200 bg-slate-50/50 p-4 space-y-2.5">
                  <div className="flex items-start gap-2">
                    <span className="shrink-0 rounded-md bg-[#0072ce] px-2 py-0.5 font-mono text-xs font-bold text-white">
                      {q.id}
                    </span>
                    <span className="text-sm font-semibold text-slate-900">{q.prompt}</span>
                  </div>
                  <p className="text-xs text-slate-600 prose-pretty">{q.why_we_ask}</p>

                  {q.answer_type === "choice" && q.options.length > 0 ? (
                    <fieldset className="space-y-1.5">
                      <legend className="sr-only">{q.prompt}</legend>
                      {q.options.map((opt) => {
                        const selected = (answers[q.id] ?? q.default) === opt;
                        return (
                          <label
                            key={opt}
                            className={`flex items-start gap-2.5 rounded-lg border px-3 py-2 text-xs cursor-pointer transition-colors ${
                              selected
                                ? "border-[#0072ce] bg-sky-50/70 text-slate-900 font-medium"
                                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                            }`}
                          >
                            <input
                              type="radio"
                              name={`question-${q.id}`}
                              value={opt}
                              checked={selected}
                              onChange={() => setDraftAnswers((prev) => ({ ...prev, [q.id]: opt }))}
                              className="mt-0.5 accent-[#0072ce]"
                            />
                            <span>
                              {opt}
                              {opt === q.default && (
                                <span className="ml-2 rounded bg-sky-100 px-1.5 py-0.5 text-[10px] font-semibold text-[#0057a3]">
                                  Default
                                </span>
                              )}
                            </span>
                          </label>
                        );
                      })}
                    </fieldset>
                  ) : (
                    <div>
                      <label htmlFor={`q-input-${q.id}`} className="sr-only">
                        {q.prompt}
                      </label>
                      <input
                        id={`q-input-${q.id}`}
                        type="text"
                        value={answers[q.id] ?? q.default}
                        onChange={(ev) => setDraftAnswers((prev) => ({ ...prev, [q.id]: ev.target.value }))}
                        className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900"
                      />
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Continue Controls */}
      {!analyzing && (
        <div className="flex flex-wrap items-center justify-end gap-3">
          <button
            type="button"
            onClick={() => handleSubmit(true)}
            disabled={submitting}
            className="rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-60 cursor-pointer"
          >
            Continue with defaults
          </button>
          <button
            type="button"
            onClick={() => handleSubmit(false)}
            disabled={submitting}
            className="inline-flex items-center gap-2 rounded-xl bg-[#0072ce] px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-[#005aa3] disabled:opacity-60 cursor-pointer"
          >
            <Sparkles className="h-4 w-4" aria-hidden="true" />
            {submitting ? "Building brief..." : "Apply Answers & Build Brief"}
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      )}
    </div>
  );
}
