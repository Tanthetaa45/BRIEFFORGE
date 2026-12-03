/*
 * WHAT THIS FILE IS FOR
 *   Validation of the answers draft and building the POST /answers payload.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Used by components/analysis/ResolutionPanel.tsx.
 *
 * ON THE FRONTEND
 *   The 'please answer this question' hints and what is sent when the user submits.
 */
import type { Conflict, Question } from "./types";

export type DraftAnswers = Record<string, string>;

export interface ResolutionValidationResult {
  valid: boolean;
  missingConflictIds: string[];
  missingQuestionIds: string[];
  resolvedBlockingCount: number;
  totalBlockingCount: number;
  resolvedQuestionCount: number;
  totalQuestionCount: number;
}

function getEffectiveValue(
  id: string,
  draftAnswers: DraftAnswers,
  submittedAnswers: Record<string, string>,
): string {
  const draft = draftAnswers[id];
  if (draft !== undefined) {
    return draft.trim();
  }
  const submitted = submittedAnswers[id];
  return submitted !== undefined ? submitted.trim() : "";
}

/**
 * Validate whether all required blocking conflicts and follow-up questions have an explicit
 * answer (or, for questions, an explicit user-confirmed deferral to the backend default).
 * Non-blocking conflicts are informational and never block submission.
 */
export function validateResolutionDraft(
  conflicts: Conflict[],
  questions: Question[],
  draftAnswers: DraftAnswers,
  deferredQuestionIds: ReadonlySet<string>,
  submittedAnswers: Record<string, string> = {},
): ResolutionValidationResult {
  const missingConflictIds: string[] = [];
  let totalBlockingCount = 0;
  let resolvedBlockingCount = 0;

  for (const conflict of conflicts) {
    if (!conflict.blocking) {
      continue;
    }
    totalBlockingCount += 1;
    const value = getEffectiveValue(conflict.id, draftAnswers, submittedAnswers);
    if (value.length > 0) {
      resolvedBlockingCount += 1;
    } else {
      missingConflictIds.push(conflict.id);
    }
  }

  const missingQuestionIds: string[] = [];
  let resolvedQuestionCount = 0;

  for (const question of questions) {
    const isDeferred = deferredQuestionIds.has(question.id);
    const value = getEffectiveValue(question.id, draftAnswers, submittedAnswers);
    if (isDeferred || value.length > 0) {
      resolvedQuestionCount += 1;
    } else {
      missingQuestionIds.push(question.id);
    }
  }

  return {
    valid: missingConflictIds.length === 0 && missingQuestionIds.length === 0,
    missingConflictIds,
    missingQuestionIds,
    resolvedBlockingCount,
    totalBlockingCount,
    resolvedQuestionCount,
    totalQuestionCount: questions.length,
  };
}

/**
 * Build the exact `{ [id]: value }` dictionary expected by `POST /sessions/{id}/answers`.
 * - Includes only known conflict and question IDs with non-empty trimmed values.
 * - Omits explicitly deferred questions so the backend `n_ask_user` node applies `question.default`
 *   natively via `setdefault` (and flags affected brief rows with `default_applied`).
 */
export function buildAnswersPayload(
  conflicts: Conflict[],
  questions: Question[],
  draftAnswers: DraftAnswers,
  deferredQuestionIds: ReadonlySet<string>,
  submittedAnswers: Record<string, string> = {},
): Record<string, string> {
  const payload: Record<string, string> = {};

  for (const conflict of conflicts) {
    const value = getEffectiveValue(conflict.id, draftAnswers, submittedAnswers);
    if (value.length > 0) {
      payload[conflict.id] = value;
    }
  }

  for (const question of questions) {
    if (deferredQuestionIds.has(question.id)) {
      continue;
    }
    const value = getEffectiveValue(question.id, draftAnswers, submittedAnswers);
    if (value.length > 0) {
      payload[question.id] = value;
    }
  }

  return payload;
}
