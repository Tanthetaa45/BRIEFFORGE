/*
 * WHAT THIS FILE IS FOR
 *   Server-Sent-Events client for GET /sessions/{id}/analyze: parses each frame (stage, payload, terminal
 *   stages needs_input / in_review / final / error) and reports transport and parse errors.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Used by lib/use-analysis-session.ts; frames are produced by backend/app/routes (the LangGraph stream).
 *
 * ON THE FRONTEND
 *   The live updates in the analysis timeline.
 */
import { getAnalyzeStreamUrl } from "./api";
import type {
  AnalyzeEvent,
  AnalyzeStage,
  AskUserEventPayload,
  AssembleEventPayload,
  ConflictsEventPayload,
  DoneEventPayload,
  ErrorEventPayload,
  ExtractEventPayload,
  FinalizeEventPayload,
  LocateEventPayload,
  NeedsInputEventPayload,
  ParseEmailEventPayload,
  ReviewEventPayload,
  RippleEventPayload,
  RowsReadyEventPayload,
  SessionStatus,
  TerminalAnalyzeStage,
  VerifyEventPayload,
} from "./types";

export type SseErrorKind = "parse_error" | "transport_error";

export class SseError extends Error {
  readonly kind: SseErrorKind;
  readonly rawData?: string;
  readonly readyState?: number;

  constructor(
    message: string,
    kind: SseErrorKind,
    options?: { rawData?: string; readyState?: number },
  ) {
    super(message);
    this.name = "SseError";
    this.kind = kind;
    this.rawData = options?.rawData;
    this.readyState = options?.readyState;
  }
}

export const ANALYZE_STAGES: ReadonlySet<AnalyzeStage> = new Set<AnalyzeStage>([
  "extract",
  "parse_email",
  "locate",
  "ripple",
  "conflicts",
  "needs_input",
  "ask_user",
  "assemble",
  "verify",
  "review",
  "rows_ready",
  "finalize",
  "done",
  "error",
]);

export const TERMINAL_ANALYZE_STAGES: ReadonlySet<TerminalAnalyzeStage> =
  new Set<TerminalAnalyzeStage>(["needs_input", "rows_ready", "done", "error"]);

const VALID_SESSION_STATUSES: ReadonlySet<SessionStatus> = new Set<SessionStatus>([
  "analyzing",
  "needs_input",
  "in_review",
  "final",
]);

export function isAnalyzeStage(value: string): value is AnalyzeStage {
  return ANALYZE_STAGES.has(value as AnalyzeStage);
}

export function isTerminalAnalyzeStage(stage: string): stage is TerminalAnalyzeStage {
  return TERMINAL_ANALYZE_STAGES.has(stage as TerminalAnalyzeStage);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

function isSessionStatus(value: unknown): value is SessionStatus {
  return typeof value === "string" && VALID_SESSION_STATUSES.has(value as SessionStatus);
}

function narrowEventPayload(
  stage: AnalyzeStage,
  rawPayload: unknown,
  rawData: string,
): AnalyzeEvent | SseError {
  const payload = rawPayload === undefined ? {} : rawPayload;
  if (!isRecord(payload)) {
    return new SseError(
      `SSE stage "${stage}" payload must be a JSON object.`,
      "parse_error",
      { rawData },
    );
  }

  switch (stage) {
    case "extract": {
      if (typeof payload.elements !== "number" || !isStringArray(payload.warnings)) {
        return new SseError(
          'SSE stage "extract" payload is missing numeric elements count or warnings array.',
          "parse_error",
          { rawData },
        );
      }
      return {
        stage: "extract",
        payload: {
          elements: payload.elements,
          warnings: payload.warnings,
        } satisfies ExtractEventPayload,
      };
    }

    case "parse_email":
      return { stage: "parse_email", payload: payload as ParseEmailEventPayload };

    case "locate":
      return { stage: "locate", payload: payload as LocateEventPayload };

    case "ripple":
      return { stage: "ripple", payload: payload as RippleEventPayload };

    case "conflicts":
      return { stage: "conflicts", payload: payload as ConflictsEventPayload };

    case "needs_input": {
      if (!Array.isArray(payload.conflicts) || !Array.isArray(payload.questions)) {
        return new SseError(
          'SSE stage "needs_input" payload must include conflicts and questions arrays.',
          "parse_error",
          { rawData },
        );
      }
      return { stage: "needs_input", payload: payload as unknown as NeedsInputEventPayload };
    }

    case "ask_user":
      return { stage: "ask_user", payload: payload as AskUserEventPayload };

    case "assemble":
      return { stage: "assemble", payload: payload as AssembleEventPayload };

    case "verify":
      return { stage: "verify", payload: payload as VerifyEventPayload };

    case "review":
      return { stage: "review", payload: payload as ReviewEventPayload };

    case "rows_ready": {
      if (!Array.isArray(payload.rows) || !Array.isArray(payload.do_not_change)) {
        return new SseError(
          'SSE stage "rows_ready" payload must include rows and do_not_change arrays.',
          "parse_error",
          { rawData },
        );
      }
      return { stage: "rows_ready", payload: payload as unknown as RowsReadyEventPayload };
    }

    case "finalize":
      return { stage: "finalize", payload: payload as FinalizeEventPayload };

    case "done": {
      if (!isSessionStatus(payload.status)) {
        return new SseError(
          'SSE stage "done" payload must include a valid session status.',
          "parse_error",
          { rawData },
        );
      }
      return {
        stage: "done",
        payload: { status: payload.status } satisfies DoneEventPayload,
      };
    }

    case "error": {
      const message =
        typeof payload.message === "string" && payload.message.trim()
          ? payload.message
          : "Analysis failed.";
      return {
        stage: "error",
        payload: { message } satisfies ErrorEventPayload,
      };
    }
  }
}

export type ParsedAnalyzeFrame =
  | { ok: true; kind: "event"; event: AnalyzeEvent }
  | { ok: true; kind: "unknown"; stage: string; payload: unknown }
  | { ok: false; error: SseError };

/**
 * Parse and validate one raw SSE `data:` frame from `GET /sessions/{id}/analyze`.
 * Never throws; returns a discriminated result for known stages, unknown stages, or malformed JSON.
 */
export function parseAnalyzeMessage(rawData: string): ParsedAnalyzeFrame {
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawData);
  } catch {
    return {
      ok: false,
      error: new SseError("Received malformed JSON from analysis stream.", "parse_error", {
        rawData,
      }),
    };
  }

  if (!isRecord(parsed) || typeof parsed.stage !== "string" || !parsed.stage.trim()) {
    return {
      ok: false,
      error: new SseError("SSE frame is missing a valid string stage.", "parse_error", {
        rawData,
      }),
    };
  }

  const stage = parsed.stage;
  const payload = "payload" in parsed ? parsed.payload : {};

  if (!isAnalyzeStage(stage)) {
    return { ok: true, kind: "unknown", stage, payload };
  }

  const narrowed = narrowEventPayload(stage, payload, rawData);
  if (narrowed instanceof SseError) {
    return { ok: false, error: narrowed };
  }

  return { ok: true, kind: "event", event: narrowed };
}

export interface AnalyzeStreamHandlers {
  /** Called when the EventSource connection opens. */
  onOpen?: () => void;
  /** Called for every recognized, validated AnalyzeEvent (including terminal stages). */
  onEvent?: (event: AnalyzeEvent) => void;
  /** Called when the backend emits a pipeline `stage: "error"` event. */
  onStageError?: (payload: ErrorEventPayload) => void;
  /** Called after a terminal stage (`needs_input`, `rows_ready`, `done`, `error`) closes the stream. */
  onTerminal?: (event: AnalyzeEvent) => void;
  /** Called when an unrecognized stage arrives (stream remains open). */
  onUnknownStage?: (stage: string, payload: unknown) => void;
  /** Called when an incoming SSE frame contains malformed JSON or invalid structure. */
  onParseError?: (error: SseError) => void;
  /**
   * Called on EventSource transport failure.
   * `reconnecting` is true when EventSource is attempting native reconnection (readyState === CONNECTING)
   * and false when the connection is permanently closed (readyState === CLOSED).
   */
  onTransportError?: (error: SseError, info: { reconnecting: boolean }) => void;
}

export interface AnalyzeStreamSubscription {
  /** Closes the underlying EventSource, detaches all listeners, and suppresses future callbacks. */
  unsubscribe: () => void;
  /** Returns true once unsubscribed or closed after a terminal stage / fatal transport close. */
  isClosed: () => boolean;
}

export interface AnalyzeStreamOptions {
  /** Optional EventSource constructor override for testing. */
  EventSourceImpl?: typeof EventSource;
}

/**
 * Subscribe to the backend SSE analysis stream (`GET /sessions/{sessionId}/analyze`).
 *
 * Lifecycle notes:
 * - Listens to the standard `message` event (backend frames use `data: {"stage", "payload"}\n\n`).
 * - Keep-alive comments (`: keep-alive`) are ignored natively by EventSource.
 * - On terminal stages (`needs_input`, `rows_ready`, `done`, `error`), closes the EventSource
 *   immediately before notifying handlers so the browser does not reconnect when the server
 *   ends the HTTP stream.
 * - On transport `error`, preserves native EventSource reconnection while `readyState === CONNECTING`
 *   and cleans up when `readyState === CLOSED`.
 */
export function subscribeAnalyzeStream(
  sessionId: string,
  handlers: AnalyzeStreamHandlers,
  options?: AnalyzeStreamOptions,
): AnalyzeStreamSubscription {
  const EventSourceCtor = options?.EventSourceImpl ?? globalThis.EventSource;
  if (typeof EventSourceCtor !== "function") {
    throw new SseError(
      "EventSource is not available in this runtime environment.",
      "transport_error",
    );
  }

  const url = getAnalyzeStreamUrl(sessionId);
  const source = new EventSourceCtor(url);
  let closed = false;

  const cleanup = () => {
    if (closed) return;
    closed = true;
    source.removeEventListener("open", handleOpen);
    source.removeEventListener("message", handleMessage);
    source.removeEventListener("error", handleError);
    source.close();
  };

  const handleOpen = () => {
    if (closed) return;
    handlers.onOpen?.();
  };

  const handleMessage = (event: MessageEvent) => {
    if (closed) return;
    const rawData = typeof event.data === "string" ? event.data : String(event.data ?? "");
    const result = parseAnalyzeMessage(rawData);

    if (!result.ok) {
      handlers.onParseError?.(result.error);
      return;
    }

    if (result.kind === "unknown") {
      handlers.onUnknownStage?.(result.stage, result.payload);
      return;
    }

    const analyzeEvent = result.event;
    if (isTerminalAnalyzeStage(analyzeEvent.stage)) {
      // Close before invoking callbacks so the server's stream EOF cannot trigger a reconnect
      // or a spurious transport error.
      cleanup();
      handlers.onEvent?.(analyzeEvent);
      if (analyzeEvent.stage === "error") {
        handlers.onStageError?.(analyzeEvent.payload);
      }
      handlers.onTerminal?.(analyzeEvent);
      return;
    }

    handlers.onEvent?.(analyzeEvent);
  };

  const handleError = () => {
    if (closed) return;
    const readyState = source.readyState;
    const reconnecting = readyState === EventSourceCtor.CONNECTING;
    const error = new SseError(
      reconnecting
        ? "Analysis stream connection interrupted; waiting for browser to reconnect."
        : "Analysis stream connection closed unexpectedly.",
      "transport_error",
      { readyState },
    );

    if (!reconnecting) {
      cleanup();
    }

    handlers.onTransportError?.(error, { reconnecting });
  };

  source.addEventListener("open", handleOpen);
  source.addEventListener("message", handleMessage);
  source.addEventListener("error", handleError);

  return {
    unsubscribe: cleanup,
    isClosed: () => closed,
  };
}
