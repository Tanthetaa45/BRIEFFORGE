/*
 * WHAT THIS FILE IS FOR
 *   React context holding the active session's metadata (id, file names), saved in sessionStorage.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Provided in app/layout.tsx; written by UploadWorkspace, read by AppShell and the session page.
 *
 * ON THE FRONTEND
 *   The app remembering which job you are on across reloads of the tab.
 */
"use client";

import { createContext, useCallback, useContext, useMemo, useSyncExternalStore } from "react";
import type { ReactNode } from "react";

export interface ActiveSessionMeta {
  sessionId: string;
  isSample: boolean;
  artworkName: string;
  sheetName: string | null;
  createdAt: string;
}

interface SessionContextValue {
  session: ActiveSessionMeta | null;
  setActiveSession: (meta: ActiveSessionMeta) => void;
  clearActiveSession: () => void;
}

const STORAGE_KEY = "briefforge.active_session_meta";

const SessionContext = createContext<SessionContextValue | null>(null);

const sessionListeners = new Set<() => void>();

let cachedRaw: string | null | undefined = undefined;
let cachedMeta: ActiveSessionMeta | null = null;

function getSessionSnapshot(): ActiveSessionMeta | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (raw === cachedRaw) {
      return cachedMeta;
    }
    cachedRaw = raw;
    if (!raw) {
      cachedMeta = null;
      return null;
    }
    const parsed: unknown = JSON.parse(raw);
    if (
      parsed &&
      typeof parsed === "object" &&
      typeof (parsed as ActiveSessionMeta).sessionId === "string"
    ) {
      cachedMeta = parsed as ActiveSessionMeta;
      return cachedMeta;
    }
    cachedMeta = null;
    return null;
  } catch {
    return cachedMeta;
  }
}

function getSessionServerSnapshot(): ActiveSessionMeta | null {
  return null;
}

function subscribeSession(listener: () => void): () => void {
  sessionListeners.add(listener);
  return () => {
    sessionListeners.delete(listener);
  };
}

function notifySessionListeners(): void {
  sessionListeners.forEach((listener) => listener());
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const session = useSyncExternalStore(
    subscribeSession,
    getSessionSnapshot,
    getSessionServerSnapshot,
  );

  const setActiveSession = useCallback((meta: ActiveSessionMeta) => {
    const serialized = JSON.stringify(meta);
    cachedMeta = meta;
    cachedRaw = serialized;
    try {
      // Persist only non-sensitive metadata (never uploaded file contents or email body).
      window.sessionStorage.setItem(STORAGE_KEY, serialized);
    } catch {
      // Ignore storage write errors in restricted browsing contexts.
    }
    notifySessionListeners();
  }, []);

  const clearActiveSession = useCallback(() => {
    cachedMeta = null;
    cachedRaw = null;
    try {
      window.sessionStorage.removeItem(STORAGE_KEY);
    } catch {
      // Ignore storage errors.
    }
    notifySessionListeners();
  }, []);

  const value = useMemo<SessionContextValue>(
    () => ({ session, setActiveSession, clearActiveSession }),
    [session, setActiveSession, clearActiveSession],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionContextValue {
  const ctx = useContext(SessionContext);
  if (!ctx) {
    throw new Error("useSession must be used within a SessionProvider");
  }
  return ctx;
}
