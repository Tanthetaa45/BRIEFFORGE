/*
 * WHAT THIS FILE IS FOR
 *   The hook that drives a session page: loads state and elements, subscribes to the analyze SSE stream,
 *   tracks phase (analyzing / needs_input / in_review / final / error), submits answers and refreshes data.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Used by app/sessions/[sessionId]/page.tsx; calls lib/api.ts and lib/sse.ts.
 *
 * ON THE FRONTEND
 *   Everything that changes on the session page while the agent works.
 */
"use client";

import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import {
  ApiError,
  addSessionDoNotChange,
  addSessionManualRow,
  decideSessionRow,
  deleteSessionDoNotChange,
  finalizeSession,
  getSessionBrief,
  getSessionElements,
  getSessionIssues,
  getSessionState,
  submitSessionAnswers,
  updateSessionDoNotChange,
} from "./api";
import { SseError, subscribeAnalyzeStream } from "./sse";
import type { AnalyzeStreamSubscription } from "./sse";
import type {
  AnalyzeEvent,
  AnalyzeStage,
  ArtworkElement,
  BriefRow,
  Conflict,
  DoNotChange,
  DoNotChangeCreateRequest,
  DoNotChangeUpdateRequest,
  EmailChange,
  ElementsResponse,
  ErrorEventPayload,
  FinalSnapshot,
  FinalizeResponse,
  ImpliedChange,
  IssuesResponse,
  Locator,
  ManualRowRequest,
  PageSize,
  Question,
  RowDecisionRequest,
  Sentence,
  SessionState,
  SessionStatus,
} from "./types";

// ---------------------------------------------------------------------------
// Public state & action types
// ---------------------------------------------------------------------------

export type AnalysisPhase =
  | "loading"
  | "analyzing"
  | "needs_input"
  | "in_review"
  | "final"
  | "error";

export type StreamConnectionState =
  | "idle"
  | "connecting"
  | "open"
  | "reconnecting"
  | "closed";

export type AnswerSubmissionState =
  | { status: "idle" }
  | { status: "submitting" }
  | { status: "error"; error: ApiError };

export type ApiErrorSource = "state" | "elements" | "terminal_hydrate";

export interface UnknownStageRecord {
  stage: string;
  payload: unknown;
}

export interface AnalysisSessionState {
  sessionId: string;
  phase: AnalysisPhase;
  connection: StreamConnectionState;
  sessionState: SessionState | null;

  /** Most recent SSE stage observed (or inferred on reload). */
  currentStage: AnalyzeStage | null;
  /** Deduplicated ordered list of completed pipeline stages. */
  completedStages: AnalyzeStage[];
  /** Element count reported by the `extract` SSE event (before/alongside GET /elements). */
  extractedElementCount: number | null;

  // Hydrated & streamed domain data
  elements: ArtworkElement[];
  /** True once elements have been hydrated from checkpoint state or GET /elements (including empty []). */
  elementsHydrated: boolean;
  elementsLoading: boolean;
  pageSizes: PageSize[];
  warnings: string[];
  fallbacks: string[];
  sentences: Sentence[];
  changes: EmailChange[];
  locators: Locator[];
  implied: ImpliedChange[];
  conflicts: Conflict[];
  questions: Question[];
  answers: Record<string, string>;
  rows: BriefRow[];
  doNotChange: DoNotChange[];

  // Distinct error categories (never conflated)
  apiError: ApiError | null;
  apiErrorSource: ApiErrorSource | null;
  pipelineError: ErrorEventPayload | null;
  transportError: SseError | null;
  parseErrors: SseError[];
  unknownStages: UnknownStageRecord[];

  // Answer submission lifecycle
  answerSubmission: AnswerSubmissionState;

  // Per-row review decision lifecycle (keyed by row ID)
  rowDecisionPending: Record<string, boolean>;
  rowDecisionErrors: Record<string, ApiError>;

  // Manual row creation, Do-Not-Change, and finalization lifecycle
  manualRowSubmitting: boolean;
  manualRowError: ApiError | null;
  dncMutating: boolean;
  dncError: ApiError | null;
  finalizing: boolean;
  finalizeError: ApiError | null;
  finalSnapshot: FinalSnapshot | null;
}

export interface UseAnalysisSessionResult extends AnalysisSessionState {
  /** Submit answers / conflict resolutions via POST /answers and resume /analyze over SSE. */
  submitAnswers: (answers: Record<string, string>) => Promise<boolean>;
  /** Persist a row review decision (PATCH /rows/{id}); returns updated BriefRow or null on failure. */
  decideRow: (rowId: string, decision: RowDecisionRequest) => Promise<BriefRow | null>;
  /** Create a reviewer-written manual row (POST /rows); returns created BriefRow or null on failure. */
  addManualRow: (input: ManualRowRequest) => Promise<BriefRow | null>;
  /** Create a custom Do-Not-Change group (POST /do-not-change). */
  addDoNotChangeGroup: (input: DoNotChangeCreateRequest) => Promise<DoNotChange | null>;
  /** Update a custom Do-Not-Change group (PATCH /do-not-change/{group}). */
  updateDoNotChangeGroup: (
    groupName: string,
    input: DoNotChangeUpdateRequest,
  ) => Promise<DoNotChange | null>;
  /** Delete a custom Do-Not-Change group (DELETE /do-not-change/{group}). */
  deleteDoNotChangeGroup: (groupName: string) => Promise<boolean>;
  /** Finalize and lock the brief (POST /finalize); hydrates immutable snapshot on success. */
  finalizeBrief: () => Promise<FinalizeResponse | null>;
  /** Re-fetch GET /state and re-enter the appropriate phase (safe for load-error recovery). */
  reload: () => void;
  /**
   * Re-open GET /analyze after a fatal transport disconnect while phase is "analyzing".
   * Does not restart a failed pipeline or re-run paused/completed sessions.
   */
  reconnectStream: () => void;
  /** Manually refresh extracted artwork elements via GET /elements. */
  refreshElements: () => Promise<void>;
}

// ---------------------------------------------------------------------------
// Pure state helpers (exported for independent unit testing)
// ---------------------------------------------------------------------------

export function createInitialAnalysisState(sessionId: string): AnalysisSessionState {
  return {
    sessionId,
    phase: "loading",
    connection: "idle",
    sessionState: null,
    currentStage: null,
    completedStages: [],
    extractedElementCount: null,
    elements: [],
    elementsHydrated: false,
    elementsLoading: false,
    pageSizes: [],
    warnings: [],
    fallbacks: [],
    sentences: [],
    changes: [],
    locators: [],
    implied: [],
    conflicts: [],
    questions: [],
    answers: {},
    rows: [],
    doNotChange: [],
    apiError: null,
    apiErrorSource: null,
    pipelineError: null,
    transportError: null,
    parseErrors: [],
    unknownStages: [],
    answerSubmission: { status: "idle" },
    rowDecisionPending: {},
    rowDecisionErrors: {},
    manualRowSubmitting: false,
    manualRowError: null,
    dncMutating: false,
    dncError: null,
    finalizing: false,
    finalizeError: null,
    finalSnapshot: null,
  };
}

function appendStage(stages: AnalyzeStage[], stage: AnalyzeStage): AnalyzeStage[] {
  return stages.includes(stage) ? stages : [...stages, stage];
}

function mergeUniqueStrings(existing: string[], incoming?: string[]): string[] {
  if (!incoming || incoming.length === 0) return existing;
  const merged = new Set(existing);
  for (const item of incoming) {
    merged.add(item);
  }
  return Array.from(merged);
}

export function phaseFromSessionStatus(status: SessionStatus): AnalysisPhase {
  switch (status) {
    case "analyzing":
      return "analyzing";
    case "needs_input":
      return "needs_input";
    case "in_review":
      return "in_review";
    case "final":
      return "final";
  }
}

/**
 * Deterministically infer completed pipeline stages from a checkpointed SessionState
 * (used when hydrating after a page reload).
 */
export function deriveCompletedStagesFromState(state: SessionState): AnalyzeStage[] {
  const completed: AnalyzeStage[] = [];

  if (state.elements !== undefined || (state.page_sizes !== undefined && state.page_sizes.length > 0)) {
    completed.push("extract");
  }
  if (state.sentences !== undefined || state.changes !== undefined) {
    completed.push("parse_email");
  }
  if (state.locators !== undefined) {
    completed.push("locate");
  }
  if (state.implied !== undefined) {
    completed.push("ripple");
  }
  if (
    state.conflicts !== undefined ||
    state.questions !== undefined ||
    state.status === "needs_input" ||
    state.status === "in_review" ||
    state.status === "final"
  ) {
    completed.push("conflicts");
  }
  if (state.status === "needs_input") {
    completed.push("needs_input");
  }
  if (state.answers !== undefined && Object.keys(state.answers).length > 0 && state.status !== "needs_input") {
    completed.push("ask_user");
  }
  if (state.status === "in_review" || state.status === "final") {
    completed.push("assemble", "verify", "rows_ready");
  }
  if (state.status === "final") {
    completed.push("review", "finalize", "done");
  }

  return completed;
}

/**
 * Determine whether a terminal SSE event (`needs_input`, `rows_ready`, or `done`) arrived
 * without the earlier hydration events (e.g. after a mid-run refresh when the backend replayed
 * only the pause/completion frame).
 */
export function needsTerminalCheckpointHydration(
  state: AnalysisSessionState,
  event: AnalyzeEvent,
  observedInCurrentStream?: ReadonlySet<AnalyzeStage>,
): boolean {
  if (event.stage !== "needs_input" && event.stage !== "rows_ready" && event.stage !== "done") {
    return false;
  }

  const hasStage = (stage: AnalyzeStage): boolean =>
    state.completedStages.includes(stage) || Boolean(observedInCurrentStream?.has(stage));

  const elementsRequestedInStream = Boolean(observedInCurrentStream?.has("extract"));
  const missingElements =
    !state.elementsHydrated && !state.elementsLoading && !elementsRequestedInStream;
  if (missingElements) {
    return true;
  }

  const requiredStages: AnalyzeStage[] =
    event.stage === "rows_ready" || event.stage === "done"
      ? ["extract", "parse_email", "locate", "ripple", "conflicts", "assemble", "verify"]
      : ["extract", "parse_email", "locate", "ripple", "conflicts"];

  return requiredStages.some((stage) => !hasStage(stage));
}

export function hydrateFromSessionState(
  prev: AnalysisSessionState,
  sessionState: SessionState,
): AnalysisSessionState {
  const completedStages = deriveCompletedStagesFromState(sessionState);
  const currentStage =
    completedStages.length > 0 ? completedStages[completedStages.length - 1] : null;
  const hasElements = sessionState.elements !== undefined;
  const elements = hasElements ? sessionState.elements! : prev.elements;

  return {
    ...prev,
    sessionId: sessionState.session_id,
    phase: phaseFromSessionStatus(sessionState.status),
    sessionState,
    currentStage,
    completedStages,
    extractedElementCount: hasElements ? elements.length : prev.extractedElementCount,
    elements,
    elementsHydrated: hasElements ? true : prev.elementsHydrated,
    pageSizes: sessionState.page_sizes ?? prev.pageSizes,
    warnings: sessionState.warnings ?? prev.warnings,
    fallbacks: sessionState.fallbacks ?? prev.fallbacks,
    sentences: sessionState.sentences ?? prev.sentences,
    changes: sessionState.changes ?? prev.changes,
    locators: sessionState.locators ?? prev.locators,
    implied: sessionState.implied ?? prev.implied,
    conflicts: sessionState.conflicts ?? prev.conflicts,
    questions: sessionState.questions ?? prev.questions,
    answers: sessionState.answers ?? prev.answers,
    rows: sessionState.rows ?? prev.rows,
    doNotChange: sessionState.do_not_change ?? prev.doNotChange,
    finalSnapshot:
      sessionState.final_snapshot !== undefined
        ? sessionState.final_snapshot
        : prev.finalSnapshot,
    apiError: null,
    apiErrorSource: null,
    pipelineError: null,
  };
}

export function applyAnalyzeEvent(
  prev: AnalysisSessionState,
  event: AnalyzeEvent,
): AnalysisSessionState {
  const updateSessionStatus = (status: SessionStatus): SessionState | null =>
    prev.sessionState ? { ...prev.sessionState, status } : null;

  switch (event.stage) {
    case "extract":
      return {
        ...prev,
        phase: "analyzing",
        currentStage: "extract",
        completedStages: appendStage(prev.completedStages, "extract"),
        extractedElementCount: event.payload.elements,
        warnings: event.payload.warnings,
      };

    case "parse_email":
      return {
        ...prev,
        phase: "analyzing",
        currentStage: "parse_email",
        completedStages: appendStage(prev.completedStages, "parse_email"),
        sentences: event.payload.sentences ?? prev.sentences,
        changes: event.payload.changes ?? prev.changes,
        fallbacks: mergeUniqueStrings(prev.fallbacks, event.payload.fallbacks),
      };

    case "locate":
      return {
        ...prev,
        phase: "analyzing",
        currentStage: "locate",
        completedStages: appendStage(prev.completedStages, "locate"),
        locators: event.payload.locators ?? prev.locators,
        fallbacks: mergeUniqueStrings(prev.fallbacks, event.payload.fallbacks),
      };

    case "ripple":
      return {
        ...prev,
        phase: "analyzing",
        currentStage: "ripple",
        completedStages: appendStage(prev.completedStages, "ripple"),
        implied: event.payload.implied ?? prev.implied,
        fallbacks: mergeUniqueStrings(prev.fallbacks, event.payload.fallbacks),
      };

    case "conflicts":
      return {
        ...prev,
        phase: "analyzing",
        currentStage: "conflicts",
        completedStages: appendStage(prev.completedStages, "conflicts"),
        conflicts: event.payload.conflicts ?? prev.conflicts,
        questions: event.payload.questions ?? prev.questions,
        fallbacks: mergeUniqueStrings(prev.fallbacks, event.payload.fallbacks),
      };

    case "needs_input":
      return {
        ...prev,
        phase: "needs_input",
        connection: "closed",
        currentStage: "needs_input",
        completedStages: appendStage(prev.completedStages, "needs_input"),
        sessionState: updateSessionStatus("needs_input"),
        conflicts: event.payload.conflicts,
        questions: event.payload.questions,
        transportError: null,
      };

    case "ask_user":
      return {
        ...prev,
        phase: "analyzing",
        currentStage: "ask_user",
        completedStages: appendStage(prev.completedStages, "ask_user"),
        answers: event.payload.answers ?? prev.answers,
        fallbacks: mergeUniqueStrings(prev.fallbacks, event.payload.fallbacks),
      };

    case "assemble":
      return {
        ...prev,
        phase: "analyzing",
        currentStage: "assemble",
        completedStages: appendStage(prev.completedStages, "assemble"),
        rows: event.payload.rows ?? prev.rows,
        doNotChange: event.payload.do_not_change ?? prev.doNotChange,
        fallbacks: mergeUniqueStrings(prev.fallbacks, event.payload.fallbacks),
      };

    case "verify":
      return {
        ...prev,
        phase: "analyzing",
        currentStage: "verify",
        completedStages: appendStage(prev.completedStages, "verify"),
        rows: event.payload.rows ?? prev.rows,
        fallbacks: mergeUniqueStrings(prev.fallbacks, event.payload.fallbacks),
      };

    case "review":
      return {
        ...prev,
        currentStage: "review",
        completedStages: appendStage(prev.completedStages, "review"),
        fallbacks: mergeUniqueStrings(prev.fallbacks, event.payload.fallbacks),
      };

    case "rows_ready":
      return {
        ...prev,
        phase: "in_review",
        connection: "closed",
        currentStage: "rows_ready",
        completedStages: appendStage(prev.completedStages, "rows_ready"),
        sessionState: updateSessionStatus("in_review"),
        rows: event.payload.rows,
        doNotChange: event.payload.do_not_change,
        transportError: null,
      };

    case "finalize":
      return {
        ...prev,
        currentStage: "finalize",
        completedStages: appendStage(prev.completedStages, "finalize"),
        sessionState:
          prev.sessionState && event.payload.final_version !== undefined
            ? {
                ...prev.sessionState,
                final_version: event.payload.final_version,
                status: "final",
              }
            : prev.sessionState,
        fallbacks: mergeUniqueStrings(prev.fallbacks, event.payload.fallbacks),
      };

    case "done":
      return {
        ...prev,
        phase: phaseFromSessionStatus(event.payload.status),
        connection: "closed",
        currentStage: "done",
        completedStages: appendStage(prev.completedStages, "done"),
        sessionState: updateSessionStatus(event.payload.status),
        transportError: null,
      };

    case "error":
      return {
        ...prev,
        phase: "error",
        connection: "closed",
        currentStage: "error",
        pipelineError: event.payload,
        transportError: null,
      };
  }
}

// ---------------------------------------------------------------------------
// Internal reducer actions
// ---------------------------------------------------------------------------

export type AnalysisSessionAction =
  | { type: "RESET_FOR_LOAD"; sessionId: string }
  | { type: "HYDRATE_SUCCESS"; sessionState: SessionState }
  | { type: "HYDRATE_ERROR"; error: ApiError }
  | { type: "TERMINAL_HYDRATE_SUCCESS"; sessionState: SessionState; terminalEvent: AnalyzeEvent }
  | { type: "TERMINAL_HYDRATE_ERROR"; error: ApiError }
  | { type: "ELEMENTS_LOADING" }
  | { type: "ELEMENTS_LOADED"; data: ElementsResponse }
  | { type: "ELEMENTS_ERROR"; error: ApiError }
  | { type: "ISSUES_LOADED"; data: IssuesResponse }
  | { type: "STREAM_CONNECTING" }
  | { type: "STREAM_OPEN" }
  | { type: "STREAM_EVENT"; event: AnalyzeEvent }
  | { type: "STREAM_PARSE_ERROR"; error: SseError }
  | { type: "STREAM_UNKNOWN_STAGE"; stage: string; payload: unknown }
  | { type: "STREAM_TRANSPORT_ERROR"; error: SseError; reconnecting: boolean }
  | { type: "ANSWERS_SUBMITTING" }
  | { type: "ANSWERS_SUBMITTED"; status: SessionStatus; answers: Record<string, string> }
  | { type: "ANSWERS_ERROR"; error: ApiError }
  | { type: "ROW_DECISION_PENDING"; rowId: string }
  | { type: "ROW_DECISION_SAVED"; row: BriefRow }
  | { type: "ROW_DECISION_ERROR"; rowId: string; error: ApiError }
  | { type: "DO_NOT_CHANGE_SYNCED"; doNotChange: DoNotChange[] }
  | { type: "MANUAL_ROW_SUBMITTING" }
  | { type: "MANUAL_ROW_ADDED"; row: BriefRow }
  | { type: "MANUAL_ROW_ERROR"; error: ApiError }
  | { type: "DNC_MUTATING" }
  | { type: "DNC_MUTATION_SAVED"; doNotChange: DoNotChange[] }
  | { type: "DNC_MUTATION_ERROR"; error: ApiError }
  | { type: "FINALIZING" }
  | { type: "FINALIZED"; finalVersion: number; sessionState: SessionState | null }
  | { type: "FINALIZE_ERROR"; error: ApiError };

export function analysisSessionReducer(
  state: AnalysisSessionState,
  action: AnalysisSessionAction,
): AnalysisSessionState {
  switch (action.type) {
    case "RESET_FOR_LOAD":
      return createInitialAnalysisState(action.sessionId);

    case "HYDRATE_SUCCESS":
      return hydrateFromSessionState(state, action.sessionState);

    case "HYDRATE_ERROR":
      return {
        ...state,
        phase: "error",
        connection: "idle",
        apiError: action.error,
        apiErrorSource: "state",
      };

    case "TERMINAL_HYDRATE_SUCCESS": {
      const hydrated = hydrateFromSessionState(state, action.sessionState);
      // Preserve the closed SSE connection and authoritative terminal event payload.
      const merged = applyAnalyzeEvent(
        { ...hydrated, connection: "closed" },
        action.terminalEvent,
      );
      return {
        ...merged,
        completedStages:
          hydrated.completedStages.length >= merged.completedStages.length
            ? hydrated.completedStages
            : merged.completedStages,
      };
    }

    case "TERMINAL_HYDRATE_ERROR":
      return {
        ...state,
        apiError: action.error,
        apiErrorSource: "terminal_hydrate",
      };

    case "ELEMENTS_LOADING":
      return {
        ...state,
        elementsLoading: true,
      };

    case "ELEMENTS_LOADED":
      return {
        ...state,
        elementsLoading: false,
        elementsHydrated: true,
        elements: action.data.elements,
        extractedElementCount: action.data.elements.length,
        pageSizes: action.data.page_sizes,
        warnings: action.data.warnings,
        apiError: state.apiErrorSource === "elements" ? null : state.apiError,
        apiErrorSource: state.apiErrorSource === "elements" ? null : state.apiErrorSource,
      };

    case "ELEMENTS_ERROR":
      return {
        ...state,
        elementsLoading: false,
        apiError: action.error,
        apiErrorSource: "elements",
      };

    case "ISSUES_LOADED":
      return {
        ...state,
        conflicts: action.data.conflicts,
        questions: action.data.questions,
      };

    case "STREAM_CONNECTING":
      return {
        ...state,
        phase: "analyzing",
        connection: "connecting",
        pipelineError: null,
        transportError: null,
      };

    case "STREAM_OPEN":
      return {
        ...state,
        connection: "open",
        transportError: null,
      };

    case "STREAM_EVENT":
      return applyAnalyzeEvent(state, action.event);

    case "STREAM_PARSE_ERROR":
      return {
        ...state,
        parseErrors: [...state.parseErrors, action.error],
      };

    case "STREAM_UNKNOWN_STAGE":
      return {
        ...state,
        unknownStages: [
          ...state.unknownStages,
          { stage: action.stage, payload: action.payload },
        ],
      };

    case "STREAM_TRANSPORT_ERROR":
      return {
        ...state,
        connection: action.reconnecting ? "reconnecting" : "closed",
        transportError: action.error,
      };

    case "ANSWERS_SUBMITTING":
      return {
        ...state,
        // Advancing runId in submitAnswers invalidates any prior in-flight GET /elements request;
        // clear elementsLoading without altering elementsHydrated.
        elementsLoading: false,
        answerSubmission: { status: "submitting" },
      };

    case "ANSWERS_SUBMITTED":
      return {
        ...state,
        phase: "analyzing",
        sessionState: state.sessionState
          ? { ...state.sessionState, status: action.status }
          : null,
        answers: { ...state.answers, ...action.answers },
        answerSubmission: { status: "idle" },
        apiError: null,
        apiErrorSource: null,
        pipelineError: null,
        transportError: null,
      };

    case "ANSWERS_ERROR":
      return {
        ...state,
        answerSubmission: { status: "error", error: action.error },
      };

    case "ROW_DECISION_PENDING": {
      const nextErrors = { ...state.rowDecisionErrors };
      delete nextErrors[action.rowId];
      return {
        ...state,
        rowDecisionPending: { ...state.rowDecisionPending, [action.rowId]: true },
        rowDecisionErrors: nextErrors,
      };
    }

    case "ROW_DECISION_SAVED": {
      const nextPending = { ...state.rowDecisionPending };
      delete nextPending[action.row.id];
      const nextErrors = { ...state.rowDecisionErrors };
      delete nextErrors[action.row.id];
      return {
        ...state,
        rows: state.rows.map((r) => (r.id === action.row.id ? action.row : r)),
        rowDecisionPending: nextPending,
        rowDecisionErrors: nextErrors,
      };
    }

    case "ROW_DECISION_ERROR": {
      const nextPending = { ...state.rowDecisionPending };
      delete nextPending[action.rowId];
      return {
        ...state,
        rowDecisionPending: nextPending,
        rowDecisionErrors: { ...state.rowDecisionErrors, [action.rowId]: action.error },
      };
    }

    case "DO_NOT_CHANGE_SYNCED":
      return {
        ...state,
        doNotChange: action.doNotChange,
      };

    case "MANUAL_ROW_SUBMITTING":
      return {
        ...state,
        manualRowSubmitting: true,
        manualRowError: null,
      };

    case "MANUAL_ROW_ADDED":
      return {
        ...state,
        manualRowSubmitting: false,
        manualRowError: null,
        rows: [...state.rows, action.row],
      };

    case "MANUAL_ROW_ERROR":
      return {
        ...state,
        manualRowSubmitting: false,
        manualRowError: action.error,
      };

    case "DNC_MUTATING":
      return {
        ...state,
        dncMutating: true,
        dncError: null,
      };

    case "DNC_MUTATION_SAVED":
      return {
        ...state,
        dncMutating: false,
        dncError: null,
        doNotChange: action.doNotChange,
      };

    case "DNC_MUTATION_ERROR":
      return {
        ...state,
        dncMutating: false,
        dncError: action.error,
      };

    case "FINALIZING":
      return {
        ...state,
        finalizing: true,
        finalizeError: null,
      };

    case "FINALIZED": {
      if (action.sessionState) {
        const hydrated = hydrateFromSessionState(state, action.sessionState);
        return {
          ...hydrated,
          phase: "final",
          finalizing: false,
          finalizeError: null,
        };
      }
      return {
        ...state,
        phase: "final",
        finalizing: false,
        finalizeError: null,
        currentStage: "done",
        completedStages: appendStage(
          appendStage(appendStage(state.completedStages, "review"), "finalize"),
          "done",
        ),
        sessionState: state.sessionState
          ? { ...state.sessionState, status: "final", final_version: action.finalVersion }
          : null,
      };
    }

    case "FINALIZE_ERROR":
      return {
        ...state,
        finalizing: false,
        finalizeError: action.error,
      };
  }
}

// ---------------------------------------------------------------------------
// React hook
// ---------------------------------------------------------------------------

function toApiError(err: unknown, fallbackMessage: string): ApiError {
  if (err instanceof ApiError) {
    return err;
  }
  return new ApiError(fallbackMessage, 0, false);
}

export function useAnalysisSession(sessionId: string): UseAnalysisSessionResult {
  const [state, dispatch] = useReducer(
    analysisSessionReducer,
    sessionId,
    createInitialAnalysisState,
  );
  const [reloadNonce, setReloadNonce] = useState(0);

  // Monotonic run counter guards all async REST fetches & SSE callbacks against stale sessionId / unmount.
  const runIdRef = useRef(0);
  const subscriptionRef = useRef<AnalyzeStreamSubscription | null>(null);
  const submittingRef = useRef(false);
  const manualRowSubmittingRef = useRef(false);
  const dncMutatingRef = useRef(false);
  const finalizingRef = useRef(false);
  const pendingRowIdsRef = useRef<Set<string>>(new Set());
  const dncSyncSeqRef = useRef(0);
  const stateRef = useRef(state);
  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  const closeActiveStream = useCallback(() => {
    if (subscriptionRef.current) {
      subscriptionRef.current.unsubscribe();
      subscriptionRef.current = null;
    }
  }, []);

  const fetchElementsForRun = useCallback(
    async (targetSessionId: string, expectedRunId: number) => {
      dispatch({ type: "ELEMENTS_LOADING" });
      try {
        const data = await getSessionElements(targetSessionId);
        if (runIdRef.current !== expectedRunId) return;
        dispatch({ type: "ELEMENTS_LOADED", data });
      } catch (err) {
        if (runIdRef.current !== expectedRunId) return;
        dispatch({
          type: "ELEMENTS_ERROR",
          error: toApiError(err, "Unable to load extracted artwork elements."),
        });
      }
    },
    [],
  );

  const hydrateAfterTerminalEvent = useCallback(
    async (targetSessionId: string, expectedRunId: number, terminalEvent: AnalyzeEvent) => {
      try {
        const sessionState = await getSessionState(targetSessionId);
        if (runIdRef.current !== expectedRunId) return;
        dispatch({ type: "TERMINAL_HYDRATE_SUCCESS", sessionState, terminalEvent });
        if (sessionState.elements === undefined) {
          void fetchElementsForRun(targetSessionId, expectedRunId);
        }
      } catch (err) {
        if (runIdRef.current !== expectedRunId) return;
        dispatch({
          type: "TERMINAL_HYDRATE_ERROR",
          error: toApiError(err, "Unable to hydrate checkpoint data after analysis paused."),
        });
      }
    },
    [fetchElementsForRun],
  );

  const openStreamForRun = useCallback(
    (targetSessionId: string, expectedRunId: number) => {
      closeActiveStream();
      dispatch({ type: "STREAM_CONNECTING" });

      try {
        // Track stages observed synchronously on this stream so rapid bursts don't lag behind stateRef.
        const observedInCurrentStream = new Set<AnalyzeStage>();
        const sub = subscribeAnalyzeStream(targetSessionId, {
          onOpen: () => {
            if (runIdRef.current !== expectedRunId) return;
            dispatch({ type: "STREAM_OPEN" });
          },
          onEvent: (event) => {
            if (runIdRef.current !== expectedRunId) return;
            observedInCurrentStream.add(event.stage);
            const shouldHydrateCheckpoint = needsTerminalCheckpointHydration(
              stateRef.current,
              event,
              observedInCurrentStream,
            );
            dispatch({ type: "STREAM_EVENT", event });

            // The `extract` SSE payload contains only element count + warnings; fetch full
            // extracted elements (including Gemini Vision/OCR detections) right after extract.
            if (event.stage === "extract") {
              void fetchElementsForRun(targetSessionId, expectedRunId);
              return;
            }

            // If a terminal pause/completion frame arrived after a mid-run refresh without earlier
            // stream events, re-hydrate checkpoint state (and /elements if still absent).
            if (shouldHydrateCheckpoint) {
              void hydrateAfterTerminalEvent(targetSessionId, expectedRunId, event);
            }
          },
          onParseError: (error) => {
            if (runIdRef.current !== expectedRunId) return;
            dispatch({ type: "STREAM_PARSE_ERROR", error });
          },
          onUnknownStage: (stage, payload) => {
            if (runIdRef.current !== expectedRunId) return;
            dispatch({ type: "STREAM_UNKNOWN_STAGE", stage, payload });
          },
          onTransportError: (error, { reconnecting }) => {
            if (runIdRef.current !== expectedRunId) return;
            if (!reconnecting) {
              subscriptionRef.current = null;
            }
            dispatch({ type: "STREAM_TRANSPORT_ERROR", error, reconnecting });
          },
          onTerminal: () => {
            if (runIdRef.current !== expectedRunId) return;
            subscriptionRef.current = null;
          },
        });
        subscriptionRef.current = sub;
      } catch (err) {
        if (runIdRef.current !== expectedRunId) return;
        const sseErr =
          err instanceof SseError
            ? err
            : new SseError("Unable to open analysis stream.", "transport_error");
        dispatch({ type: "STREAM_TRANSPORT_ERROR", error: sseErr, reconnecting: false });
      }
    },
    [closeActiveStream, fetchElementsForRun, hydrateAfterTerminalEvent],
  );

  // Initial hydration & reload lifecycle (StrictMode-safe: cleanup invalidates runId before async resolves).
  useEffect(() => {
    const runId = ++runIdRef.current;
    closeActiveStream();
    submittingRef.current = false;
    manualRowSubmittingRef.current = false;
    dncMutatingRef.current = false;
    finalizingRef.current = false;
    pendingRowIdsRef.current.clear();
    dncSyncSeqRef.current += 1;

    let active = true;

    async function hydrate() {
      if (stateRef.current.sessionId !== sessionId) {
        dispatch({ type: "RESET_FOR_LOAD", sessionId });
      }

      try {
        const sessionState = await getSessionState(sessionId);
        if (!active || runIdRef.current !== runId) return;

        dispatch({ type: "HYDRATE_SUCCESS", sessionState });

        if (sessionState.status === "analyzing") {
          // A freshly created session has status="analyzing" and waits for /analyze to begin;
          // an already-running session is serialized by the backend's per-session lock.
          if (sessionState.elements === undefined && sessionState.page_sizes !== undefined) {
            void fetchElementsForRun(sessionId, runId);
          }
          openStreamForRun(sessionId, runId);
          return;
        }

        // For paused/completed sessions (needs_input, in_review, final), never restart /analyze.
        // Only fetch /elements when absent from checkpoint state (preserve legitimate empty []).
        if (sessionState.elements === undefined) {
          void fetchElementsForRun(sessionId, runId);
        }

        if (sessionState.status === "needs_input") {
          try {
            const issues = await getSessionIssues(sessionId);
            if (!active || runIdRef.current !== runId) return;
            dispatch({ type: "ISSUES_LOADED", data: issues });
          } catch (err) {
            if (!active || runIdRef.current !== runId) return;
            // Only surface if checkpointed state lacked conflicts/questions; otherwise keep hydrated state.
            if (
              (!sessionState.conflicts || sessionState.conflicts.length === 0) &&
              (!sessionState.questions || sessionState.questions.length === 0)
            ) {
              dispatch({
                type: "HYDRATE_ERROR",
                error: toApiError(err, "Unable to load session conflicts and questions."),
              });
            }
          }
        }
      } catch (err) {
        if (!active || runIdRef.current !== runId) return;
        dispatch({
          type: "HYDRATE_ERROR",
          error: toApiError(err, "Unable to load session state."),
        });
      }
    }

    void hydrate();

    return () => {
      active = false;
      runIdRef.current += 1;
      closeActiveStream();
    };
  }, [sessionId, reloadNonce, closeActiveStream, fetchElementsForRun, openStreamForRun]);

  const submitAnswers = useCallback(
    async (answers: Record<string, string>): Promise<boolean> => {
      // Synchronous ref guard prevents duplicate submissions from rapid clicks or StrictMode re-renders.
      if (submittingRef.current) return false;

      const current = stateRef.current;
      // Backend POST /answers only accepts submissions in needs_input or in_review.
      if (current.phase !== "needs_input" && current.phase !== "in_review") {
        return false;
      }

      submittingRef.current = true;
      // Advance runId so any in-flight terminal checkpoint hydration from the paused state cannot
      // overwrite the resumed analyzing phase.
      const runId = ++runIdRef.current;
      dispatch({ type: "ANSWERS_SUBMITTING" });

      try {
        const res = await submitSessionAnswers(sessionId, answers);
        if (runIdRef.current !== runId) {
          return false;
        }

        dispatch({
          type: "ANSWERS_SUBMITTED",
          status: res.status,
          answers,
        });

        // POST /answers queues graph resumption; opening a fresh /analyze stream executes it.
        openStreamForRun(sessionId, runId);
        return true;
      } catch (err) {
        if (runIdRef.current !== runId) {
          return false;
        }
        dispatch({
          type: "ANSWERS_ERROR",
          error: toApiError(err, "Unable to submit answers."),
        });
        return false;
      } finally {
        submittingRef.current = false;
      }
    },
    [sessionId, openStreamForRun],
  );

  const reload = useCallback(() => {
    closeActiveStream();
    dispatch({ type: "RESET_FOR_LOAD", sessionId });
    setReloadNonce((n) => n + 1);
  }, [closeActiveStream, sessionId]);

  const reconnectStream = useCallback(() => {
    const current = stateRef.current;
    // Only reconnect when actively analyzing and the transport closed fatally; never blindly
    // restart a pipeline error or a paused/finalized session.
    if (current.phase !== "analyzing" || current.connection !== "closed") {
      return;
    }
    openStreamForRun(sessionId, runIdRef.current);
  }, [sessionId, openStreamForRun]);

  const refreshElements = useCallback(async () => {
    await fetchElementsForRun(sessionId, runIdRef.current);
  }, [sessionId, fetchElementsForRun]);

  const decideRow = useCallback(
    async (rowId: string, decision: RowDecisionRequest): Promise<BriefRow | null> => {
      // Prevent concurrent PATCH requests on the same row.
      if (pendingRowIdsRef.current.has(rowId)) {
        return null;
      }
      if (stateRef.current.phase !== "in_review") {
        return null;
      }

      pendingRowIdsRef.current.add(rowId);
      const expectedRunId = runIdRef.current;
      dispatch({ type: "ROW_DECISION_PENDING", rowId });

      try {
        const updatedRow = await decideSessionRow(sessionId, rowId, decision);
        if (runIdRef.current !== expectedRunId) {
          return null;
        }

        dispatch({ type: "ROW_DECISION_SAVED", row: updatedRow });

        // Rejecting a row with linked artwork elements moves them into the backend's
        // "Rejected changes" Do-Not-Change group. Refresh only `do_not_change` (never
        // overwriting `rows`) and guard with a monotonic sequence against stale responses.
        if (decision.status === "rejected" && updatedRow.element_ids.length > 0) {
          const syncSeq = ++dncSyncSeqRef.current;
          void getSessionBrief(sessionId)
            .then((brief) => {
              if (runIdRef.current !== expectedRunId || dncSyncSeqRef.current !== syncSeq) {
                return;
              }
              dispatch({ type: "DO_NOT_CHANGE_SYNCED", doNotChange: brief.do_not_change });
            })
            .catch(() => {
              // Non-fatal: row rejection succeeded and persisted; DNC will sync on next reload.
            });
        }

        return updatedRow;
      } catch (err) {
        if (runIdRef.current !== expectedRunId) {
          return null;
        }
        dispatch({
          type: "ROW_DECISION_ERROR",
          rowId,
          error: toApiError(err, `Unable to update row ${rowId}.`),
        });
        return null;
      } finally {
        pendingRowIdsRef.current.delete(rowId);
      }
    },
    [sessionId],
  );

  const addManualRow = useCallback(
    async (input: ManualRowRequest): Promise<BriefRow | null> => {
      if (manualRowSubmittingRef.current) return null;
      if (stateRef.current.phase !== "in_review") return null;

      manualRowSubmittingRef.current = true;
      const expectedRunId = runIdRef.current;
      dispatch({ type: "MANUAL_ROW_SUBMITTING" });

      try {
        const created = await addSessionManualRow(sessionId, input);
        if (runIdRef.current !== expectedRunId) return null;
        dispatch({ type: "MANUAL_ROW_ADDED", row: created });
        return created;
      } catch (err) {
        if (runIdRef.current !== expectedRunId) return null;
        dispatch({
          type: "MANUAL_ROW_ERROR",
          error: toApiError(err, "Unable to add manual brief row."),
        });
        return null;
      } finally {
        manualRowSubmittingRef.current = false;
      }
    },
    [sessionId],
  );

  const addDoNotChangeGroup = useCallback(
    async (input: DoNotChangeCreateRequest): Promise<DoNotChange | null> => {
      if (dncMutatingRef.current) return null;
      if (stateRef.current.phase !== "in_review") return null;

      dncMutatingRef.current = true;
      const expectedRunId = runIdRef.current;
      const syncSeq = ++dncSyncSeqRef.current;
      dispatch({ type: "DNC_MUTATING" });

      try {
        const res = await addSessionDoNotChange(sessionId, input);
        if (runIdRef.current !== expectedRunId || dncSyncSeqRef.current !== syncSeq) {
          return null;
        }
        dispatch({ type: "DNC_MUTATION_SAVED", doNotChange: res.do_not_change });
        return res.group;
      } catch (err) {
        if (runIdRef.current !== expectedRunId) return null;
        dispatch({
          type: "DNC_MUTATION_ERROR",
          error: toApiError(err, "Unable to create Do-Not-Change group."),
        });
        return null;
      } finally {
        dncMutatingRef.current = false;
      }
    },
    [sessionId],
  );

  const updateDoNotChangeGroup = useCallback(
    async (
      groupName: string,
      input: DoNotChangeUpdateRequest,
    ): Promise<DoNotChange | null> => {
      if (dncMutatingRef.current) return null;
      if (stateRef.current.phase !== "in_review") return null;

      dncMutatingRef.current = true;
      const expectedRunId = runIdRef.current;
      const syncSeq = ++dncSyncSeqRef.current;
      dispatch({ type: "DNC_MUTATING" });

      try {
        const res = await updateSessionDoNotChange(sessionId, groupName, input);
        if (runIdRef.current !== expectedRunId || dncSyncSeqRef.current !== syncSeq) {
          return null;
        }
        dispatch({ type: "DNC_MUTATION_SAVED", doNotChange: res.do_not_change });
        return res.group;
      } catch (err) {
        if (runIdRef.current !== expectedRunId) return null;
        dispatch({
          type: "DNC_MUTATION_ERROR",
          error: toApiError(err, `Unable to update Do-Not-Change group "${groupName}".`),
        });
        return null;
      } finally {
        dncMutatingRef.current = false;
      }
    },
    [sessionId],
  );

  const deleteDoNotChangeGroup = useCallback(
    async (groupName: string): Promise<boolean> => {
      if (dncMutatingRef.current) return false;
      if (stateRef.current.phase !== "in_review") return false;

      dncMutatingRef.current = true;
      const expectedRunId = runIdRef.current;
      const syncSeq = ++dncSyncSeqRef.current;
      dispatch({ type: "DNC_MUTATING" });

      try {
        const res = await deleteSessionDoNotChange(sessionId, groupName);
        if (runIdRef.current !== expectedRunId || dncSyncSeqRef.current !== syncSeq) {
          return false;
        }
        dispatch({ type: "DNC_MUTATION_SAVED", doNotChange: res.do_not_change });
        return true;
      } catch (err) {
        if (runIdRef.current !== expectedRunId) return false;
        dispatch({
          type: "DNC_MUTATION_ERROR",
          error: toApiError(err, `Unable to delete Do-Not-Change group "${groupName}".`),
        });
        return false;
      } finally {
        dncMutatingRef.current = false;
      }
    },
    [sessionId],
  );

  const finalizeBrief = useCallback(async (): Promise<FinalizeResponse | null> => {
    if (finalizingRef.current) return null;
    if (stateRef.current.phase !== "in_review") return null;

    finalizingRef.current = true;
    const expectedRunId = runIdRef.current;
    dispatch({ type: "FINALIZING" });

    try {
      const res = await finalizeSession(sessionId);
      if (runIdRef.current !== expectedRunId) return null;

      // Hydrate authoritative finalized state (including immutable final_snapshot) from backend.
      let freshState: SessionState | null = null;
      try {
        freshState = await getSessionState(sessionId);
      } catch {
        // Fallback to local status/version update if follow-up GET /state fails transiently.
      }
      if (runIdRef.current !== expectedRunId) return null;

      dispatch({
        type: "FINALIZED",
        finalVersion: res.final_version,
        sessionState: freshState,
      });
      return res;
    } catch (err) {
      if (runIdRef.current !== expectedRunId) return null;
      dispatch({
        type: "FINALIZE_ERROR",
        error: toApiError(err, "Unable to finalize revision brief."),
      });
      return null;
    } finally {
      finalizingRef.current = false;
    }
  }, [sessionId]);

  return {
    ...state,
    submitAnswers,
    decideRow,
    addManualRow,
    addDoNotChangeGroup,
    updateDoNotChangeGroup,
    deleteDoNotChangeGroup,
    finalizeBrief,
    reload,
    reconnectStream,
    refreshElements,
  };
}
