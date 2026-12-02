import type {
  ArtworkElement,
  BriefRow,
  Conflict,
  DoNotChange,
  PageSize,
  Question,
  RowStatus,
  SessionState,
} from "./types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  body: unknown;

  constructor(status: number, message: string, body?: unknown) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    cache: "no-store",
  });
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }
  if (!res.ok) {
    const detail =
      data && typeof data === "object" && "detail" in data
        ? String((data as { detail: unknown }).detail)
        : `Request failed with HTTP ${res.status}`;
    throw new ApiError(res.status, detail, data);
  }
  return data as T;
}

export async function checkHealth(): Promise<boolean> {
  try {
    const data = await requestJson<{ status: string }>("/health");
    return data.status === "ok";
  } catch {
    return false;
  }
}

export async function createSession(
  artwork: File,
  email: string,
  sheet?: File | null,
): Promise<{ session_id: string }> {
  const form = new FormData();
  form.append("artwork", artwork);
  form.append("email", email);
  if (sheet) {
    form.append("sheet", sheet);
  }
  return requestJson<{ session_id: string }>("/sessions", {
    method: "POST",
    body: form,
  });
}

export async function createSampleSession(): Promise<{ session_id: string }> {
  return requestJson<{ session_id: string }>("/sessions/sample", {
    method: "POST",
  });
}

export async function getSessionState(sessionId: string): Promise<SessionState> {
  return requestJson<SessionState>(`/sessions/${encodeURIComponent(sessionId)}/state`);
}

export async function getSessionElements(sessionId: string): Promise<{
  elements: ArtworkElement[];
  page_sizes: PageSize[];
  warnings: string[];
}> {
  return requestJson(`/sessions/${encodeURIComponent(sessionId)}/elements`);
}

export async function getSessionIssues(sessionId: string): Promise<{
  conflicts: Conflict[];
  questions: Question[];
}> {
  return requestJson(`/sessions/${encodeURIComponent(sessionId)}/issues`);
}

export async function submitAnswers(
  sessionId: string,
  answers: Record<string, string>,
): Promise<{ status: string }> {
  return requestJson(`/sessions/${encodeURIComponent(sessionId)}/answers`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answers }),
  });
}

export async function getBrief(sessionId: string): Promise<{
  rows: BriefRow[];
  do_not_change: DoNotChange[];
}> {
  return requestJson(`/sessions/${encodeURIComponent(sessionId)}/brief`, {
    method: "POST",
  });
}

export async function decideRow(
  sessionId: string,
  rowId: string,
  status: Exclude<RowStatus, "pending">,
  newValue?: string,
): Promise<BriefRow> {
  return requestJson(
    `/sessions/${encodeURIComponent(sessionId)}/rows/${encodeURIComponent(rowId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status, new_value: newValue ?? null }),
    },
  );
}

export async function addManualRow(
  sessionId: string,
  payload: {
    element: string;
    current_value: string;
    new_value: string;
    location: string;
    reason: string;
  },
): Promise<BriefRow> {
  return requestJson(`/sessions/${encodeURIComponent(sessionId)}/rows`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function finalizeSession(
  sessionId: string,
): Promise<{ final_version: number }> {
  return requestJson(`/sessions/${encodeURIComponent(sessionId)}/finalize`, {
    method: "POST",
  });
}

export function getPageImageUrl(sessionId: string, pageNo: number, dpi = 150): string {
  return `${API_BASE}/sessions/${encodeURIComponent(sessionId)}/pages/${pageNo}.png?dpi=${dpi}`;
}

export function getExportUrl(
  sessionId: string,
  fmt: "pdf" | "xlsx" | "csv" | "png",
): string {
  return `${API_BASE}/sessions/${encodeURIComponent(sessionId)}/export?fmt=${fmt}`;
}
