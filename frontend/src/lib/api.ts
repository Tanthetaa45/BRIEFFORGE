import { API_BASE_URL, apiUrl } from "./config";
import type {
  CreateSessionInput,
  HealthResponse,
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
  let res: Response;
  try {
    res = await fetch(apiUrl(path), init);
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

  return (await res.json()) as T;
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
  return requestJson<SessionState>(`/sessions/${encodeURIComponent(sessionId)}/state`, {
    method: "GET",
  });
}

export function getAnalyzeStreamUrl(sessionId: string): string {
  return apiUrl(`/sessions/${encodeURIComponent(sessionId)}/analyze`);
}

export function getPageImageUrl(sessionId: string, pageNumber: number, dpi = 150): string {
  return apiUrl(`/sessions/${encodeURIComponent(sessionId)}/pages/${pageNumber}.png?dpi=${dpi}`);
}

export function getExportDownloadUrl(
  sessionId: string,
  fmt: "pdf" | "xlsx" | "csv" | "png",
): string {
  return apiUrl(`/sessions/${encodeURIComponent(sessionId)}/export?fmt=${fmt}`);
}
