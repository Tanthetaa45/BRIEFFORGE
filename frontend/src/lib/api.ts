/*
 * WHAT THIS FILE IS FOR
 *   Typed client for every backend endpoint (health, sessions, state, elements, issues, brief, answers, rows,
 *   manual rows, Do-Not-Change, finalise, page images, exports) plus ApiError for failed calls.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Called by components and lib/use-analysis-session.ts -> fetch(API_BASE_URL + path) -> backend/app/routes/*.
 *
 * ON THE FRONTEND
 *   Nothing by itself; every piece of data on screen arrives through it.
 */
import { API_BASE_URL, apiUrl } from "./config";
import type {
  AnswersRequest,
  AnswersResponse,
  BriefResponse,
  BriefRow,
  CreateSessionInput,
  DoNotChangeCreateRequest,
  DoNotChangeDeleteResponse,
  DoNotChangeMutationResponse,
  DoNotChangeUpdateRequest,
  ElementsResponse,
  ExportFormat,
  FinalizeResponse,
  HealthResponse,
  IssuesResponse,
  ManualRowRequest,
  RowDecisionRequest,
  SessionCreateResponse,
  SessionState,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly isNetworkError: boolean;

  constructor(message: string, status: number, isNetworkError = false) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.isNetworkError = isNetworkError;
  }
}

async function extractErrorMessage(res: Response): Promise<string> {
  try {
    const data: unknown = await res.json();
    if (data && typeof data === "object" && "pending" in data) {
      const pending = (data as { pending: unknown }).pending;
      if (Array.isArray(pending) && pending.length > 0) {
        const ids = pending.map((id) => String(id)).join(", ");
        return `Cannot finalize while pending rows remain: ${ids}.`;
      }
    }
    if (data && typeof data === "object" && "detail" in data) {
      const detail = (data as { detail: unknown }).detail;
      if (typeof detail === "string" && detail.trim()) {
        return detail;
      }
      if (Array.isArray(detail) && detail.length > 0) {
        const first = detail[0];
        if (first && typeof first === "object" && "msg" in first) {
          return String((first as { msg: unknown }).msg);
        }
      }
    }
  } catch {
    // Response was not JSON; fall through to status-based message.
  }
  return `Request failed with status ${res.status}.`;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }

  let res: Response;
  try {
    res = await fetch(apiUrl(path), { ...init, headers });
  } catch {
    throw new ApiError(
      `Unable to reach the BriefForge backend at ${API_BASE_URL}. Confirm the FastAPI server is running.`,
      0,
      true,
    );
  }

  if (!res.ok) {
    const message = await extractErrorMessage(res);
    throw new ApiError(message, res.status, false);
  }

  try {
    return (await res.json()) as T;
  } catch {
    throw new ApiError(
      `Received an invalid JSON response from the backend (status ${res.status}).`,
      res.status,
      false,
    );
  }
}

function sessionPath(sessionId: string, suffix: string): string {
  return `/sessions/${encodeURIComponent(sessionId)}${suffix}`;
}

export async function checkHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/health", { method: "GET" });
}

export async function createSession(input: CreateSessionInput): Promise<SessionCreateResponse> {
  const form = new FormData();
  form.append("artwork", input.artwork);
  form.append("email", input.email.trim());
  if (input.sheet) {
    form.append("sheet", input.sheet);
  }

  return requestJson<SessionCreateResponse>("/sessions", {
    method: "POST",
    body: form,
  });
}

export async function createSampleSession(): Promise<SessionCreateResponse> {
  return requestJson<SessionCreateResponse>("/sessions/sample", {
    method: "POST",
  });
}

export async function getSessionState(sessionId: string): Promise<SessionState> {
  return requestJson<SessionState>(sessionPath(sessionId, "/state"), {
    method: "GET",
  });
}

export async function getSessionElements(sessionId: string): Promise<ElementsResponse> {
  return requestJson<ElementsResponse>(sessionPath(sessionId, "/elements"), {
    method: "GET",
  });
}

export async function getSessionIssues(sessionId: string): Promise<IssuesResponse> {
  return requestJson<IssuesResponse>(sessionPath(sessionId, "/issues"), {
    method: "GET",
  });
}

/**
 * Retrieve the session's current brief rows and Do-Not-Change groups.
 * Note: the backend route is registered as POST /sessions/{session_id}/brief.
 */
export async function getSessionBrief(sessionId: string): Promise<BriefResponse> {
  return requestJson<BriefResponse>(sessionPath(sessionId, "/brief"), {
    method: "POST",
  });
}

/**
 * Store answers and conflict resolutions on the backend.
 * Note: this queues graph resumption; the next /analyze SSE stream executes the resumed graph.
 */
export async function submitSessionAnswers(
  sessionId: string,
  answers: Record<string, string>,
): Promise<AnswersResponse> {
  const body: AnswersRequest = { answers };
  return requestJson<AnswersResponse>(sessionPath(sessionId, "/answers"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
}

/**
 * Persist a reviewer decision (accepted, edited, rejected, or deferred) on one brief row.
 * Returns the updated BriefRow persisted in the LangGraph SQLite checkpoint.
 */
export async function decideSessionRow(
  sessionId: string,
  rowId: string,
  decision: RowDecisionRequest,
): Promise<BriefRow> {
  const body: RowDecisionRequest =
    decision.status === "edited"
      ? { status: "edited", new_value: decision.new_value ?? "" }
      : { status: decision.status };

  return requestJson<BriefRow>(
    sessionPath(sessionId, `/rows/${encodeURIComponent(rowId)}`),
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    },
  );
}

/** Add a reviewer-written manual brief row during review. */
export async function addSessionManualRow(
  sessionId: string,
  input: ManualRowRequest,
): Promise<BriefRow> {
  return requestJson<BriefRow>(sessionPath(sessionId, "/rows"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(input),
  });
}

/** Create a custom Do-Not-Change group during review. */
export async function addSessionDoNotChange(
  sessionId: string,
  input: DoNotChangeCreateRequest,
): Promise<DoNotChangeMutationResponse> {
  return requestJson<DoNotChangeMutationResponse>(sessionPath(sessionId, "/do-not-change"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(input),
  });
}

/** Update a custom Do-Not-Change group's note and/or linked element IDs during review. */
export async function updateSessionDoNotChange(
  sessionId: string,
  groupName: string,
  input: DoNotChangeUpdateRequest,
): Promise<DoNotChangeMutationResponse> {
  return requestJson<DoNotChangeMutationResponse>(
    sessionPath(sessionId, `/do-not-change/${encodeURIComponent(groupName)}`),
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(input),
    },
  );
}

/** Delete a custom Do-Not-Change group during review (reserved groups cannot be deleted). */
export async function deleteSessionDoNotChange(
  sessionId: string,
  groupName: string,
): Promise<DoNotChangeDeleteResponse> {
  return requestJson<DoNotChangeDeleteResponse>(
    sessionPath(sessionId, `/do-not-change/${encodeURIComponent(groupName)}`),
    {
      method: "DELETE",
    },
  );
}

/** Lock the brief once all rows have a decision; returns { final_version } or throws ApiError (409/400). */
export async function finalizeSession(sessionId: string): Promise<FinalizeResponse> {
  return requestJson<FinalizeResponse>(sessionPath(sessionId, "/finalize"), {
    method: "POST",
  });
}

export function getAnalyzeStreamUrl(sessionId: string): string {
  return apiUrl(sessionPath(sessionId, "/analyze"));
}

export function getPageImageUrl(sessionId: string, pageNumber: number, dpi = 150): string {
  return apiUrl(sessionPath(sessionId, `/pages/${pageNumber}.png?dpi=${dpi}`));
}

export function getExportDownloadUrl(
  sessionId: string,
  fmt: ExportFormat,
): string {
  return apiUrl(sessionPath(sessionId, `/export?fmt=${fmt}`));
}

function parseContentDispositionFilename(header: string | null): string | null {
  if (!header) return null;
  const utf8Match = header.match(/filename\*\s*=\s*UTF-8''([^;]+)/i);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].trim());
    } catch {
      return utf8Match[1].trim();
    }
  }
  const quotedMatch = header.match(/filename\s*=\s*"([^"]+)"/i);
  if (quotedMatch?.[1]) {
    return quotedMatch[1].trim();
  }
  const plainMatch = header.match(/filename\s*=\s*([^;]+)/i);
  if (plainMatch?.[1]) {
    return plainMatch[1].trim();
  }
  return null;
}

function fallbackExportFilename(
  sessionId: string,
  fmt: ExportFormat,
  contentType: string | null,
): string {
  const safeSid = sessionId.replace(/[^A-Za-z0-9_-]/g, "") || "session";
  if (fmt === "png") {
    const ext = contentType?.includes("zip") ? "zip" : "png";
    return `briefforge-annotated-${safeSid}.${ext}`;
  }
  return `briefforge-brief-${safeSid}.${fmt}`;
}

/**
 * Fetch and trigger a browser download for a finalized session export.
 * Reads server Content-Disposition filename, preserves HTTP error details, and cleans up Blob URLs.
 */
export async function downloadSessionExport(
  sessionId: string,
  fmt: ExportFormat,
): Promise<{ filename: string }> {
  let res: Response;
  try {
    res = await fetch(getExportDownloadUrl(sessionId, fmt), { method: "GET" });
  } catch {
    throw new ApiError(
      `Unable to reach the BriefForge backend at ${API_BASE_URL}. Confirm the FastAPI server is running.`,
      0,
      true,
    );
  }

  if (!res.ok) {
    const message = await extractErrorMessage(res);
    throw new ApiError(message, res.status, false);
  }

  const blob = await res.blob();
  const filename =
    parseContentDispositionFilename(res.headers.get("Content-Disposition")) ??
    fallbackExportFilename(sessionId, fmt, res.headers.get("Content-Type"));

  const objectUrl = URL.createObjectURL(blob);
  try {
    const anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = filename;
    anchor.rel = "noopener";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  } finally {
    window.setTimeout(() => {
      URL.revokeObjectURL(objectUrl);
    }, 1000);
  }

  return { filename };
}
