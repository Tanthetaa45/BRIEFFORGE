"use client";

import { useMemo, useState } from "react";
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
    <div className="space-y-4">
      {/* Live SSE Progress Card */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="text-sm font-semibold text-slate-900">
            {analyzing ? "Analyzing artwork & change request..." : "Analysis paused — review changes & confirm details"}
          </div>
          <span className="font-mono text-xs font-semibold text-blue-700">{progressPct}%</span>
        </div>
        <div className="h-2 w-full rounded-full bg-slate-100 overflow-hidden">
          <div
            className="h-full bg-blue-600 transition-all duration-300"
            style={{ width: `${progressPct}%` }}
          />
        </div>
        <div className="flex flex-wrap gap-1.5">
          {stagesSeen.map((st, idx) => (
            <span
              key={`${st}-${idx}`}
              className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-700"
            >
              {st}
            </span>
          ))}
        </div>
      </div>

      {/* Warnings / Fallbacks Banner */}
      {(warnings.length > 0 || fallbacks.length > 0) && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-900 space-y-1">
          {warnings.map((w, i) => (
            <p key={i}>Warning: {w}</p>
          ))}
          {fallbacks.length > 0 && (
            <p>
              Demo fixture data used for unmerged/offline stage(s):{" "}
              <span className="font-mono font-semibold">{fallbacks.join(", ")}</span>
            </p>
          )}
        </div>
      )}

      {error && (
        <div role="status" aria-live="polite" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          {error}
        </div>
      )}

      {/* Accessible Tabs: Changes / Conflicts / Questions */}
      <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
        <div
          role="tablist"
          aria-label="Analysis check sections"
          onKeyDown={handleTabKeyDown}
          className="flex border-b border-slate-200 overflow-x-auto bg-slate-50 px-2"
        >
          <button
            type="button"
            role="tab"
            id="tab-changes"
            aria-selected={activeTab === "changes"}
            onClick={() => setUserTab("changes")}
            className="flex-none px-4 py-3 text-sm font-medium text-slate-700 hover:text-slate-900 cursor-pointer"
          >
            Changes ({changes.length})
          </button>
          <button
            type="button"
            role="tab"
            id="tab-conflicts"
            aria-selected={activeTab === "conflicts"}
            onClick={() => setUserTab("conflicts")}
            className="flex-none px-4 py-3 text-sm font-medium text-slate-700 hover:text-slate-900 cursor-pointer"
          >
            Conflicts ({conflicts.length})
          </button>
          <button
            type="button"
            role="tab"
            id="tab-questions"
            aria-selected={activeTab === "questions"}
            onClick={() => setUserTab("questions")}
            className="flex-none px-4 py-3 text-sm font-medium text-slate-700 hover:text-slate-900 cursor-pointer"
          >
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
          <div className="p-5 space-y-4">
            {changes.length === 0 ? (
              <p className="text-sm text-slate-500">Extracting email changes...</p>
            ) : (
              changes.map((c) => {
                const sent = sentences.find((s) => c.source_sentence_ids.includes(s.id));
                return (
                  <div key={c.id} className="rounded-lg border border-slate-200 p-4 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="rounded bg-emerald-100 px-2 py-0.5 font-mono text-xs font-semibold text-emerald-900">
                          {c.id}
                        </span>
                        <span className="text-sm font-semibold text-slate-900">
                          {c.target_description}
                        </span>
                      </div>
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600">
                        {c.theme} · {c.action}
                      </span>
                    </div>
                    <p className="text-xs text-slate-600">
                      Quote: <span className="italic">&ldquo;{c.source_quote}&rdquo;</span>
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
              <p className="text-sm text-slate-500">No conflicts detected.</p>
            ) : (
              conflicts.map((k) => (
                <div
                  key={k.id}
                  className="rounded-lg border border-red-200 bg-red-50/40 p-4 space-y-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="rounded bg-red-600 px-2 py-0.5 font-mono text-xs font-semibold text-white mr-2">
                        {k.id}
                      </span>
                      <span className="text-sm font-semibold text-slate-900">{k.description}</span>
                    </div>
                    {k.element_ids.length > 0 && (
                      <button
                        type="button"
                        onClick={() => onSelectElementIds(k.element_ids)}
                        className="shrink-0 text-xs font-medium text-blue-700 hover:underline cursor-pointer"
                      >
                        Show on artwork
                      </button>
                    )}
                  </div>

                  {/* Email says / Artwork says / Sheet says */}
                  <div className="grid gap-2 sm:grid-cols-2 text-xs">
                    {Object.entries(k.evidence).map(([src, val]) => (
                      <div key={src} className="rounded border border-slate-200 bg-white p-2.5">
                        <div className="font-semibold uppercase tracking-wide text-[10px] text-slate-500">
                          {src.replace(/_/g, " ")} says
                        </div>
                        <div className="mt-1 text-slate-800">{val}</div>
                      </div>
                    ))}
                  </div>

                  {k.options.length > 0 && (
                    <fieldset className="space-y-1.5">
                      <legend className="text-xs font-semibold text-slate-700 mb-1">
                        Choose resolution
                      </legend>
                      {k.options.map((opt) => (
                        <label
                          key={opt}
                          className="flex items-start gap-2 rounded border border-slate-200 bg-white px-3 py-2 text-xs text-slate-800 cursor-pointer hover:bg-slate-50"
                        >
                          <input
                            type="radio"
                            name={`conflict-${k.id}`}
                            value={opt}
                            checked={(answers[k.id] ?? k.default_option) === opt}
                            onChange={() => setDraftAnswers((prev) => ({ ...prev, [k.id]: opt }))}
                            className="mt-0.5 accent-blue-700"
                          />
                          <span>
                            {opt}
                            {opt === k.default_option && (
                              <span className="ml-2 text-[10px] font-semibold text-blue-700">
                                (Default)
                              </span>
                            )}
                          </span>
                        </label>
                      ))}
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
                {analyzing ? "Waiting for pipeline questions..." : "No follow-up questions required."}
              </p>
            ) : (
              questions.map((q) => (
                <div key={q.id} className="rounded-lg border border-slate-200 p-4 space-y-2.5">
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-blue-100 px-2 py-0.5 font-mono text-xs font-semibold text-blue-900">
                      {q.id}
                    </span>
                    <span className="text-sm font-semibold text-slate-900">{q.prompt}</span>
                  </div>
                  <p className="text-xs text-slate-600">{q.why_we_ask}</p>

                  {q.answer_type === "choice" && q.options.length > 0 ? (
                    <fieldset className="space-y-1.5">
                      <legend className="sr-only">{q.prompt}</legend>
                      {q.options.map((opt) => (
                        <label
                          key={opt}
                          className="flex items-start gap-2 rounded border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-800 cursor-pointer hover:bg-slate-100"
                        >
                          <input
                            type="radio"
                            name={`question-${q.id}`}
                            value={opt}
                            checked={(answers[q.id] ?? q.default) === opt}
                            onChange={() => setDraftAnswers((prev) => ({ ...prev, [q.id]: opt }))}
                            className="mt-0.5 accent-blue-700"
                          />
                          <span>
                            {opt}
                            {opt === q.default && (
                              <span className="ml-2 text-[10px] font-semibold text-blue-700">
                                (Default)
                              </span>
                            )}
                          </span>
                        </label>
                      ))}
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
                        className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-slate-900"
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
            className="rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-60 cursor-pointer"
          >
            Continue with defaults
          </button>
          <button
            type="button"
            onClick={() => handleSubmit(false)}
            disabled={submitting}
            className="rounded-lg bg-blue-700 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60 cursor-pointer"
          >
            {submitting ? "Building brief..." : "Apply Answers & Build Brief"}
          </button>
        </div>
      )}
    </div>
  );
}
