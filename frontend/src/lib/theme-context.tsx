/*
 * WHAT THIS FILE IS FOR
 *   Theme state (light / dark / system), persisted in localStorage and applied to <html>.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   ThemeProvider in app/layout.tsx; useTheme() in ThemeToggle.
 *
 * ON THE FRONTEND
 *   The colour theme the user picked.
 */
"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useSyncExternalStore,
} from "react";
import type { ReactNode } from "react";
import { THEME_STORAGE_KEY } from "./theme";
import type { ResolvedTheme, ThemePreference } from "./theme";

export { THEME_STORAGE_KEY };
export type { ResolvedTheme, ThemePreference };

interface ThemeContextValue {
  /** User-selected theme preference: "light", "dark", or "system". */
  preference: ThemePreference;
  /** Effective theme currently applied to the document: "light" or "dark". */
  resolvedTheme: ResolvedTheme;
  /** Persist a new theme preference and update the document class immediately. */
  setPreference: (next: ThemePreference) => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

const preferenceListeners = new Set<() => void>();

function isValidThemePreference(value: string | null): value is ThemePreference {
  return value === "light" || value === "dark" || value === "system";
}

function readStoredPreference(): ThemePreference {
  if (typeof window === "undefined") return "system";
  try {
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    return isValidThemePreference(stored) ? stored : "system";
  } catch {
    return "system";
  }
}

function getPreferenceServerSnapshot(): ThemePreference {
  return "system";
}

function subscribePreference(listener: () => void): () => void {
  preferenceListeners.add(listener);

  if (typeof window === "undefined") {
    return () => {
      preferenceListeners.delete(listener);
    };
  }

  const handleStorage = (event: StorageEvent) => {
    if (event.key === null || event.key === THEME_STORAGE_KEY) {
      listener();
    }
  };

  window.addEventListener("storage", handleStorage);
  return () => {
    preferenceListeners.delete(listener);
    window.removeEventListener("storage", handleStorage);
  };
}

function getSystemDarkSnapshot(): boolean {
  if (typeof window === "undefined") return false;
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

function getSystemDarkServerSnapshot(): boolean {
  return false;
}

function subscribeSystemDark(listener: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  media.addEventListener("change", listener);
  return () => {
    media.removeEventListener("change", listener);
  };
}

function applyThemeClass(resolved: ResolvedTheme): void {
  if (typeof document === "undefined") return;
  document.documentElement.classList.toggle("dark", resolved === "dark");
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const preference = useSyncExternalStore(
    subscribePreference,
    readStoredPreference,
    getPreferenceServerSnapshot,
  );
  const systemDark = useSyncExternalStore(
    subscribeSystemDark,
    getSystemDarkSnapshot,
    getSystemDarkServerSnapshot,
  );

  const resolvedTheme: ResolvedTheme =
    preference === "system" ? (systemDark ? "dark" : "light") : preference;

  useEffect(() => {
    applyThemeClass(resolvedTheme);
  }, [resolvedTheme]);

  const setPreference = useCallback((next: ThemePreference) => {
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch {
      // Ignore storage failures (e.g. private browsing restrictions).
    }

    const nextResolved: ResolvedTheme =
      next === "system" ? (getSystemDarkSnapshot() ? "dark" : "light") : next;
    applyThemeClass(nextResolved);

    preferenceListeners.forEach((listener) => listener());
  }, []);

  const value = useMemo<ThemeContextValue>(
    () => ({ preference, resolvedTheme, setPreference }),
    [preference, resolvedTheme, setPreference],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error("useTheme must be used within a ThemeProvider");
  }
  return ctx;
}
