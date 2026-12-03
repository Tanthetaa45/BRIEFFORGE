/*
 * WHAT THIS FILE IS FOR
 *   Form for the conflicts and clarifying questions the agent paused on (status needs_input).
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Questions/conflicts come from the session state; answers are validated by lib/resolution-form.ts and sent with
 *   POST /sessions/{id}/answers (lib/api.ts); the next /analyze stream resumes the graph with them.
 *
 * ON THE FRONTEND
 *   The 'needs your input' panel: one choice per question, defaults pre-selected, submit to continue.
 */
"use client";

import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  HelpCircle,
  SkipForward,
  Sparkles,
} from "lucide-react";
import { useMemo, useState } from "react";
import type { FormEvent } from "react";
import { Alert } from "@/components/ui/Alert";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import {
  buildAnswersPayload,
  validateResolutionDraft,
} from "@/lib/resolution-form";
import type { DraftAnswers } from "@/lib/resolution-form";
import type { AnalysisSessionState } from "@/lib/use-analysis-session";

interface ResolutionPanelProps {
  session: AnalysisSessionState;
  onSubmitAnswers: (answers: Record<string, string>) => Promise<boolean>;
}

function formatConflictKind(kind: string): string {
  return kind.replaceAll("_", " ");
}

export function ResolutionPanel({ session, onSubmitAnswers }: ResolutionPanelProps) {
  const [draftAnswers, setDraftAnswers] = useState<DraftAnswers>({});
  const [deferredQuestionIds, setDeferredQuestionIds] = useState<Set<string>>(() => new Set());
  const [showValidationErrors, setShowValidationErrors] = useState(false);

  const isSubmitting = session.answerSubmission.status === "submitting";
  const canInteract = session.phase === "needs_input" && !isSubmitting;

  const validation = useMemo(
    () =>
      validateResolutionDraft(
        session.conflicts,
        session.questions,
        draftAnswers,
        deferredQuestionIds,
        session.answers,
      ),
    [session.conflicts, session.questions, draftAnswers, deferredQuestionIds, session.answers],
  );

  const missingConflictSet = useMemo(
    () => new Set(validation.missingConflictIds),
    [validation.missingConflictIds],
  );
  const missingQuestionSet = useMemo(
    () => new Set(validation.missingQuestionIds),
    [validation.missingQuestionIds],
  );

  const getSelectedValue = (id: string): string => {
    if (id in draftAnswers) return draftAnswers[id];
    return session.answers[id] ?? "";
  };

  const handleSelectConflictOption = (conflictId: string, option: string) => {
    if (!canInteract) return;
    setDraftAnswers((prev) => ({ ...prev, [conflictId]: option }));
  };

  const handleSelectQuestionAnswer = (questionId: string, value: string) => {
    if (!canInteract) return;
    setDraftAnswers((prev) => ({ ...prev, [questionId]: value }));
    setDeferredQuestionIds((prev) => {
      if (!prev.has(questionId)) return prev;
      const next = new Set(prev);
      next.delete(questionId);
      return next;
    });
  };

  const handleToggleDeferQuestion = (questionId: string) => {
    if (!canInteract) return;
    setDeferredQuestionIds((prev) => {
      const next = new Set(prev);
      if (next.has(questionId)) {
        next.delete(questionId);
      } else {
        next.add(questionId);
      }
      return next;
    });
  };

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!canInteract) return;

    if (!validation.valid) {
      setShowValidationErrors(true);
      return;
    }

    setShowValidationErrors(false);
    const payload = buildAnswersPayload(
      session.conflicts,
      session.questions,
      draftAnswers,
      deferredQuestionIds,
      session.answers,
    );
    await onSubmitAnswers(payload);
  };

  const totalItems = session.conflicts.length + session.questions.length;
  const totalMissing =
    validation.missingConflictIds.length + validation.missingQuestionIds.length;

  return (
    <form onSubmit={(e) => void handleSubmit(e)} noValidate>
      <Card>
        <CardHeader
          title="Resolve Conflicts & Follow-Up Questions"
          description="Select a resolution for each blocking conflict and answer or explicitly defer each follow-up question to resume analysis."
          badge={
            <Badge tone="warning">
              {totalMissing > 0 ? `${totalMissing} required remaining` : "Ready to submit"}
            </Badge>
          }
        />

        <div className="space-y-6 p-6">
          {session.answerSubmission.status === "error" ? (
            <Alert tone="error" title="Could not submit responses">
              {session.answerSubmission.error.message}
            </Alert>
          ) : null}

          {showValidationErrors && !validation.valid ? (
            <Alert tone="warning" title="Required responses missing">
              Please resolve all required items before continuing:{" "}
              <span className="font-mono font-semibold">
                {[...validation.missingConflictIds, ...validation.missingQuestionIds].join(", ")}
              </span>
              .
            </Alert>
          ) : null}

          {totalItems === 0 ? (
            <p className="text-xs text-ink-muted">
              No conflicts or follow-up questions are awaiting input.
            </p>
          ) : null}

          {/* Conflicts Section */}
          {session.conflicts.length > 0 ? (
            <section className="space-y-3" aria-label="Conflicts requiring resolution">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-ink-subtle">
                  <AlertTriangle className="h-3.5 w-3.5 text-warning-icon" />
                  Conflicts ({session.conflicts.length})
                </h3>
                <span className="font-mono text-[11px] text-ink-muted">
                  {validation.resolvedBlockingCount}/{validation.totalBlockingCount} blocking
                  resolved
                </span>
              </div>

              <ul className="space-y-3">
                {session.conflicts.map((conflict) => {
                  const selectedValue = getSelectedValue(conflict.id);
                  const isResolved = selectedValue.trim().length > 0;
                  const hasError = showValidationErrors && missingConflictSet.has(conflict.id);

                  return (
                    <li
                      key={conflict.id}
                      className={`space-y-3 rounded-xl border p-4 transition-colors ${
                        hasError
                          ? "border-error-border bg-error-bg/40"
                          : isResolved
                            ? "border-success-border bg-surface-secondary"
                            : "border-line bg-surface-secondary"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs font-semibold text-ink">
                            {conflict.id}
                          </span>
                          <Badge tone={conflict.blocking ? "warning" : "neutral"}>
                            {formatConflictKind(conflict.kind)}
                          </Badge>
                          {conflict.blocking ? (
                            <Badge tone="danger">Blocking</Badge>
                          ) : (
                            <Badge tone="neutral">Informational (optional)</Badge>
                          )}
                        </div>

                        {isResolved ? (
                          <Badge tone="success">
                            <CheckCircle2 className="h-3 w-3" />
                            Selected
                          </Badge>
                        ) : (
                          <Badge tone={conflict.blocking ? "warning" : "neutral"}>
                            {conflict.blocking ? "Unresolved" : "Optional"}
                          </Badge>
                        )}
                      </div>

                      <p className="break-words text-xs leading-relaxed text-ink">
                        {conflict.description}
                      </p>

                      {Object.keys(conflict.evidence).length > 0 ? (
                        <dl className="grid grid-cols-1 gap-2 text-xs sm:grid-cols-2">
                          {Object.entries(conflict.evidence).map(([sourceKey, val]) => (
                            <div
                              key={sourceKey}
                              className="min-w-0 rounded-lg border border-line bg-surface px-3 py-2"
                            >
                              <dt className="text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
                                {sourceKey.replaceAll("_", " ")}
                              </dt>
                              <dd className="mt-0.5 break-words text-ink-secondary">{val}</dd>
                            </div>
                          ))}
                        </dl>
                      ) : null}

                      {conflict.options.length > 0 ? (
                        <div className="space-y-1.5">
                          <p className="text-[11px] font-medium text-ink-muted">
                            Choose resolution:
                          </p>
                          <div
                            role="radiogroup"
                            aria-label={`Resolution options for ${conflict.id}`}
                            className="flex flex-wrap gap-2"
                          >
                            {conflict.options.map((option) => {
                              const isSelected = selectedValue === option;
                              const isSuggested =
                                Boolean(conflict.default_option) &&
                                option === conflict.default_option;

                              return (
                                <button
                                  key={option}
                                  type="button"
                                  role="radio"
                                  aria-checked={isSelected}
                                  disabled={!canInteract}
                                  onClick={() => handleSelectConflictOption(conflict.id, option)}
                                  className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-left text-xs font-medium transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus ${
                                    isSelected
                                      ? "border-accent bg-accent-soft text-accent-text"
                                      : "border-line-strong bg-surface text-ink hover:bg-surface-hover"
                                  }`}
                                >
                                  <span>{option}</span>
                                  {isSuggested ? (
                                    <span className="inline-flex items-center gap-0.5 rounded bg-surface-secondary px-1.5 py-0.5 text-[10px] font-normal text-ink-muted">
                                      <Sparkles className="h-2.5 w-2.5" />
                                      Suggested
                                    </span>
                                  ) : null}
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      ) : (
                        <div className="space-y-1">
                          <label
                            htmlFor={`conflict-input-${conflict.id}`}
                            className="text-[11px] font-medium text-ink-muted"
                          >
                            Resolution
                          </label>
                          <input
                            id={`conflict-input-${conflict.id}`}
                            type="text"
                            value={selectedValue}
                            disabled={!canInteract}
                            onChange={(e) =>
                              handleSelectConflictOption(conflict.id, e.target.value)
                            }
                            placeholder={conflict.default_option || "Enter resolution…"}
                            className="w-full rounded-lg border border-line-strong bg-surface-input px-3 py-2 text-xs text-ink placeholder:text-ink-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus disabled:bg-surface-disabled"
                          />
                        </div>
                      )}

                      {hasError ? (
                        <p role="alert" className="text-[11px] font-medium text-error-text">
                          Select a resolution for blocking conflict {conflict.id}.
                        </p>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            </section>
          ) : null}

          {/* Follow-up Questions Section */}
          {session.questions.length > 0 ? (
            <section className="space-y-3" aria-label="Follow-up questions">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-ink-subtle">
                  <HelpCircle className="h-3.5 w-3.5 text-accent-text" />
                  Follow-Up Questions ({session.questions.length})
                </h3>
                <span className="font-mono text-[11px] text-ink-muted">
                  {validation.resolvedQuestionCount}/{validation.totalQuestionCount} answered or
                  deferred
                </span>
              </div>

              <ul className="space-y-3">
                {session.questions.map((question) => {
                  const selectedValue = getSelectedValue(question.id);
                  const isDeferred = deferredQuestionIds.has(question.id);
                  const isAnswered = !isDeferred && selectedValue.trim().length > 0;
                  const hasError = showValidationErrors && missingQuestionSet.has(question.id);
                  const isChoice = question.answer_type === "choice" && question.options.length > 0;

                  return (
                    <li
                      key={question.id}
                      className={`space-y-3 rounded-xl border p-4 transition-colors ${
                        hasError
                          ? "border-error-border bg-error-bg/40"
                          : isAnswered
                            ? "border-success-border bg-surface-secondary"
                            : "border-line bg-surface-secondary"
                      }`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0 space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-xs font-semibold text-ink">
                              {question.id}
                            </span>
                            {question.rule_id ? (
                              <span className="font-mono text-[10px] text-ink-subtle">
                                {question.rule_id}
                              </span>
                            ) : null}
                            {question.blocks_rows.length > 0 ? (
                              <span className="text-[10px] text-ink-muted">
                                Affects {question.blocks_rows.join(", ")}
                              </span>
                            ) : null}
                          </div>
                          <p className="break-words text-xs font-semibold text-ink">
                            {question.prompt}
                          </p>
                          <p className="break-words text-xs text-ink-muted">
                            {question.why_we_ask}
                          </p>
                        </div>

                        <div className="flex shrink-0 items-center gap-1.5">
                          {isDeferred ? (
                            <Badge tone="neutral">Deferred (default)</Badge>
                          ) : isAnswered ? (
                            <Badge tone="success">
                              <CheckCircle2 className="h-3 w-3" />
                              Answered
                            </Badge>
                          ) : (
                            <Badge tone="warning">Unanswered</Badge>
                          )}
                        </div>
                      </div>

                      {isChoice ? (
                        <div
                          role="radiogroup"
                          aria-label={`Answer choices for ${question.id}`}
                          className="flex flex-wrap gap-2"
                        >
                          {question.options.map((option) => {
                            const isSelected = !isDeferred && selectedValue === option;
                            const isSuggested =
                              Boolean(question.default) && option === question.default;

                            return (
                              <button
                                key={option}
                                type="button"
                                role="radio"
                                aria-checked={isSelected}
                                disabled={!canInteract}
                                onClick={() => handleSelectQuestionAnswer(question.id, option)}
                                className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-left text-xs font-medium transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus ${
                                  isSelected
                                    ? "border-accent bg-accent-soft text-accent-text"
                                    : "border-line-strong bg-surface text-ink hover:bg-surface-hover"
                                }`}
                              >
                                <span>{option}</span>
                                {isSuggested ? (
                                  <span className="inline-flex items-center gap-0.5 rounded bg-surface-secondary px-1.5 py-0.5 text-[10px] font-normal text-ink-muted">
                                    <Sparkles className="h-2.5 w-2.5" />
                                    Suggested
                                  </span>
                                ) : null}
                              </button>
                            );
                          })}
                        </div>
                      ) : (
                        <div className="space-y-2">
                          <label
                            htmlFor={`question-input-${question.id}`}
                            className="sr-only"
                          >
                            {question.prompt}
                          </label>
                          <input
                            id={`question-input-${question.id}`}
                            type="text"
                            value={isDeferred ? "" : selectedValue}
                            disabled={!canInteract || isDeferred}
                            onChange={(e) =>
                              handleSelectQuestionAnswer(question.id, e.target.value)
                            }
                            placeholder={
                              question.default
                                ? `Suggested: ${question.default}`
                                : "Enter your answer…"
                            }
                            className="w-full rounded-lg border border-line-strong bg-surface-input px-3 py-2 text-xs text-ink placeholder:text-ink-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus disabled:bg-surface-disabled disabled:text-ink-muted"
                          />
                        </div>
                      )}

                      {/* Explicit suggestion / defer controls */}
                      <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5 text-[11px] text-ink-muted">
                        <span className="break-words">
                          Suggested default:{" "}
                          <span className="font-mono text-ink-secondary">{question.default}</span>
                        </span>

                        <div className="flex flex-wrap items-center gap-2">
                          {!isChoice && question.default && !isDeferred ? (
                            <button
                              type="button"
                              disabled={!canInteract}
                              onClick={() =>
                                handleSelectQuestionAnswer(question.id, question.default)
                              }
                              className="inline-flex items-center gap-1 font-medium text-accent-text hover:underline cursor-pointer disabled:opacity-50"
                            >
                              <Sparkles className="h-3 w-3" />
                              Use suggested
                            </button>
                          ) : null}

                          <button
                            type="button"
                            disabled={!canInteract}
                            onClick={() => handleToggleDeferQuestion(question.id)}
                            aria-pressed={isDeferred}
                            className="inline-flex items-center gap-1 font-medium text-ink-secondary hover:text-ink hover:underline cursor-pointer disabled:opacity-50"
                          >
                            <SkipForward className="h-3 w-3" />
                            {isDeferred ? "Answer instead" : "Defer (use default)"}
                          </button>
                        </div>
                      </div>

                      {hasError ? (
                        <p role="alert" className="text-[11px] font-medium text-error-text">
                          Provide an answer or explicitly defer {question.id}.
                        </p>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            </section>
          ) : null}

          {/* Submission Footer */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line-muted pt-4">
            <p className="text-xs text-ink-muted">
              {isSubmitting
                ? "Saving responses and resuming the LangGraph analysis stream…"
                : validation.valid
                  ? "All required responses are ready. Submitting will resume analysis and assemble the brief."
                  : `${totalMissing} required item${totalMissing === 1 ? "" : "s"} remaining before resuming.`}
            </p>

            <Button
              type="submit"
              variant="primary"
              size="md"
              disabled={!canInteract}
              loading={isSubmitting}
              icon={<ArrowRight className="h-4 w-4" />}
            >
              {isSubmitting ? "Submitting & Resuming…" : "Submit Responses & Continue"}
            </Button>
          </div>
        </div>
      </Card>
    </form>
  );
}
