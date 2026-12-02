import { API_BASE } from "./api";
import type { SSEEvent } from "./types";

const TERMINAL_STAGES = new Set(["needs_input", "rows_ready", "done", "error"]);

export function subscribeAnalyzeStream(
  sessionId: string,
  onEvent: (event: SSEEvent) => void,
  onConnectionError: (message: string) => void,
): () => void {
  const url = `${API_BASE}/sessions/${encodeURIComponent(sessionId)}/analyze`;
  const source = new EventSource(url);
  let closedCleanly = false;

  source.onmessage = (msg) => {
    try {
      const parsed = JSON.parse(msg.data) as SSEEvent;
      onEvent(parsed);
      if (TERMINAL_STAGES.has(parsed.stage)) {
        closedCleanly = true;
        source.close();
      }
    } catch {
      closedCleanly = true;
      source.close();
      onConnectionError("Received malformed progress event from backend.");
    }
  };

  source.onerror = () => {
    if (closedCleanly) return;
    source.close();
    onConnectionError("Lost connection to the analysis stream. Ensure the backend is running on port 8000.");
  };

  return () => {
    closedCleanly = true;
    source.close();
  };
}
