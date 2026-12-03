/*
 * WHAT THIS FILE IS FOR
 *   React AuthContext managing Google Sign-In JWT persistence, token expiry verification via
 *   GET /api/auth/me, logout, and the optional NEXT_PUBLIC_AUTH_BYPASS dev flag.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Provided in app/layout.tsx; consumed by GoogleSignInButton, ProtectedRoute, LandingPage, and AppShell.
 *
 * ON THE FRONTEND
 *   Nothing on its own; decides whether the user is signed in, which gates /dashboard and /sessions/{id}
 *   and shows the account / Sign out controls.
 */
"use client";

import { GoogleOAuthProvider } from "@react-oauth/google";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import type { ReactNode } from "react";
import { apiUrl } from "@/lib/config";
import type { AuthStatus, AuthUser, GoogleAuthResponse } from "./types";

const TOKEN_KEY = "briefforge.auth_token";
const USER_KEY = "briefforge.auth_user";
const GOOGLE_CLIENT_ID = (process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ?? "").trim();

export const AUTH_BYPASS = process.env.NEXT_PUBLIC_AUTH_BYPASS === "true";

interface AuthContextValue {
  status: AuthStatus;
  user: AuthUser | null;
  token: string | null;
  authBypass: boolean;
  signInWithGoogleCredential: (credential: string) => Promise<AuthUser>;
  signInWithGoogleAccessToken: (accessToken: string) => Promise<AuthUser>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function readStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

function readStoredUser(): AuthUser | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(USER_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (
      parsed &&
      typeof parsed === "object" &&
      typeof (parsed as AuthUser).id === "string" &&
      typeof (parsed as AuthUser).email === "string"
    ) {
      return parsed as AuthUser;
    }
    return null;
  } catch {
    return null;
  }
}

function writeAuthStorage(token: string, user: AuthUser): void {
  try {
    window.localStorage.setItem(TOKEN_KEY, token);
    window.localStorage.setItem(USER_KEY, JSON.stringify(user));
  } catch {
    // Ignore storage write errors in restricted contexts.
  }
}

function clearAuthStorage(): void {
  try {
    window.localStorage.removeItem(TOKEN_KEY);
    window.localStorage.removeItem(USER_KEY);
  } catch {
    // Ignore storage errors.
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [user, setUser] = useState<AuthUser | null>(null);
  const [token, setToken] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function hydrate() {
      const storedToken = readStoredToken();
      const storedUser = readStoredUser();

      if (!storedToken) {
        if (!cancelled) {
          setStatus("unauthenticated");
          setUser(null);
          setToken(null);
        }
        return;
      }

      // Optimistically hydrate cached profile while verifying JWT against backend.
      if (storedUser && !cancelled) {
        setUser(storedUser);
        setToken(storedToken);
      }

      try {
        const res = await fetch(apiUrl("/api/auth/me"), {
          method: "GET",
          headers: {
            Accept: "application/json",
            Authorization: `Bearer ${storedToken}`,
          },
        });
        if (!res.ok) {
          clearAuthStorage();
          if (!cancelled) {
            setUser(null);
            setToken(null);
            setStatus("unauthenticated");
          }
          return;
        }
        const data = (await res.json()) as { user: AuthUser };
        writeAuthStorage(storedToken, data.user);
        if (!cancelled) {
          setUser(data.user);
          setToken(storedToken);
          setStatus("authenticated");
        }
      } catch {
        // Backend unreachable: fall back to unauthenticated unless bypass is active.
        if (!cancelled) {
          setUser(storedUser);
          setToken(storedUser ? storedToken : null);
          setStatus(storedUser ? "authenticated" : "unauthenticated");
        }
      }
    }

    void hydrate();
    return () => {
      cancelled = true;
    };
  }, []);

  const exchangeGoogleToken = useCallback(
    async (requestBody: { credential?: string; access_token?: string }): Promise<AuthUser> => {
      let res: Response;
      try {
        res = await fetch(apiUrl("/api/auth/google"), {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify(requestBody),
        });
      } catch {
        throw new Error("Unable to reach the BriefForge backend to verify Google Sign-In.");
      }

      let payload: unknown = null;
      try {
        payload = await res.json();
      } catch {
        // Ignore non-JSON body.
      }

      if (!res.ok) {
        const detail =
          payload && typeof payload === "object" && "detail" in payload
            ? String((payload as { detail: unknown }).detail)
            : `Google Sign-In failed (HTTP ${res.status}).`;
        throw new Error(detail);
      }

      const data = payload as GoogleAuthResponse;
      writeAuthStorage(data.token, data.user);
      setToken(data.token);
      setUser(data.user);
      setStatus("authenticated");
      return data.user;
    },
    [],
  );

  const signInWithGoogleCredential = useCallback(
    (credential: string) => exchangeGoogleToken({ credential }),
    [exchangeGoogleToken],
  );

  const signInWithGoogleAccessToken = useCallback(
    (accessToken: string) => exchangeGoogleToken({ access_token: accessToken }),
    [exchangeGoogleToken],
  );

  const logout = useCallback(async () => {
    const currentToken = readStoredToken();
    clearAuthStorage();
    setToken(null);
    setUser(null);
    setStatus("unauthenticated");

    try {
      await fetch(apiUrl("/api/auth/logout"), {
        method: "POST",
        headers: currentToken ? { Authorization: `Bearer ${currentToken}` } : undefined,
      });
    } catch {
      // Stateless JWT logout; ignore offline network failures.
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      token,
      authBypass: AUTH_BYPASS,
      signInWithGoogleCredential,
      signInWithGoogleAccessToken,
      logout,
    }),
    [status, user, token, signInWithGoogleCredential, signInWithGoogleAccessToken, logout],
  );

  const tree = <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
  if (!GOOGLE_CLIENT_ID) return tree;
  return <GoogleOAuthProvider clientId={GOOGLE_CLIENT_ID}>{tree}</GoogleOAuthProvider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
