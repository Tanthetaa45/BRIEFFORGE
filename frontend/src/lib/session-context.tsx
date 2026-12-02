"use client";

import { createContext, useCallback, useContext, useState } from "react";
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

function readStoredMeta(): ActiveSessionMeta | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (
      parsed &&
      typeof parsed === "object" &&
      typeof (parsed as ActiveSessionMeta).sessionId === "string"
    ) {
      return parsed as ActiveSessionMeta;
    }
  } catch {
    // Ignore storage read errors.
  }
  return null;
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<ActiveSessionMeta | null>(() => readStoredMeta());

  const setActiveSession = useCallback((meta: ActiveSessionMeta) => {
    setSession(meta);
    try {
      // Persist only non-sensitive metadata (never uploaded file contents or email body).
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(meta));
    } catch {
      // Ignore storage write errors in restricted browsing contexts.
    }
  }, []);

  const clearActiveSession = useCallback(() => {
    setSession(null);
    try {
      window.sessionStorage.removeItem(STORAGE_KEY);
    } catch {
      // Ignore storage errors.
    }
  }, []);

  return (
    <SessionContext.Provider value={{ session, setActiveSession, clearActiveSession }}>
      {children}
    </SessionContext.Provider>
  );
}

export function useSession(): SessionContextValue {
  const ctx = useContext(SessionContext);
  if (!ctx) {
    throw new Error("useSession must be used within a SessionProvider");
  }
  return ctx;
}
