/*
 * WHAT THIS FILE IS FOR
 *   Always-visible Google Sign-In button using @react-oauth/google (useGoogleLogin OAuth popup),
 *   sending the verified Google access token to FastAPI POST /api/auth/google, handling loading /
 *   popup-cancelled / token-error states, redirecting to /dashboard, and rendering Sign out + Open
 *   Dashboard actions when already authenticated.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Used by LandingPage (nav + hero); calls signInWithGoogleAccessToken (AuthContext) -> POST /api/auth/google
 *   (backend/app/routes/google_auth.py) -> app JWT stored by AuthContext -> router.push('/dashboard').
 *   Without NEXT_PUBLIC_GOOGLE_CLIENT_ID it shows a setup hint, or 'Enter Dashboard (Dev Bypass)' when
 *   NEXT_PUBLIC_AUTH_BYPASS=true.
 *
 * ON THE FRONTEND
 *   The 'Sign in with Google' button, its error messages, and Sign out / Open Dashboard once signed in.
 */
"use client";

import { useGoogleLogin } from "@react-oauth/google";
import { ArrowRight, Loader2, LogOut } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useAuth } from "./AuthContext";

const GOOGLE_CLIENT_ID = (process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID ?? "").trim();

interface GoogleSignInButtonProps {
  className?: string;
  redirectTo?: string;
  variant?: "hero" | "nav";
}

function GoogleIcon() {
  return (
    <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"
      />
      <path
        fill="#FBBC05"
        d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"
      />
      <path
        fill="#EA4335"
        d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"
      />
    </svg>
  );
}

function ConfiguredGoogleTrigger({
  variant,
  verifying,
  onStart,
  onSuccessToken,
  onErrorMessage,
}: {
  variant: "hero" | "nav";
  verifying: boolean;
  onStart: () => void;
  onSuccessToken: (accessToken: string) => void;
  onErrorMessage: (message: string) => void;
}) {
  const login = useGoogleLogin({
    scope: "openid email profile",
    onSuccess: (tokenResponse) => {
      if (!tokenResponse?.access_token) {
        onErrorMessage("Google Sign-In did not return an access token. Please try again.");
        return;
      }
      onSuccessToken(tokenResponse.access_token);
    },
    onError: (err) => {
      onErrorMessage(
        err?.error_description || "Google Sign-In failed or was denied. Please try again.",
      );
    },
    onNonOAuthError: (nonOAuthErr) => {
      if (nonOAuthErr?.type === "popup_closed") {
        onErrorMessage("Google Sign-In popup was closed before completing.");
      } else if (nonOAuthErr?.type === "popup_failed_to_open") {
        onErrorMessage("Browser blocked the Google Sign-In popup. Please allow popups and retry.");
      } else {
        onErrorMessage("Google Sign-In could not open. Please try again.");
      }
    },
  });

  return (
    <button
      type="button"
      disabled={verifying}
      onClick={() => {
        onStart();
        login();
      }}
      className={
        variant === "nav"
          ? "inline-flex items-center gap-2 rounded-xl border border-pink-300/35 bg-gradient-to-r from-[#18070d] to-[#260914] px-4 py-2 text-xs font-semibold text-pink-100 shadow-md shadow-rose-950/60 transition hover:border-pink-300/70 hover:brightness-110 disabled:opacity-60 cursor-pointer"
          : "inline-flex items-center gap-2.5 rounded-xl border border-pink-200/45 bg-gradient-to-r from-[#dc143c] via-[#e11d48] to-[#f472b6] px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-rose-700/35 transition hover:brightness-110 active:scale-[0.98] disabled:opacity-60 cursor-pointer"
      }
    >
      {verifying ? (
        <Loader2 className="h-4 w-4 animate-spin shrink-0" />
      ) : (
        <span className="flex h-5 w-5 items-center justify-center rounded-full bg-white p-0.5 shadow-sm">
          <GoogleIcon />
        </span>
      )}
      <span>{verifying ? "Verifying Google account…" : "Sign in with Google"}</span>
      {!verifying && variant === "hero" ? <ArrowRight className="h-4 w-4" /> : null}
    </button>
  );
}

export function GoogleSignInButton({
  className = "",
  redirectTo = "/dashboard",
  variant = "hero",
}: GoogleSignInButtonProps) {
  const router = useRouter();
  const { status, user, authBypass, signInWithGoogleAccessToken, logout } = useAuth();
  const [verifying, setVerifying] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showSetupHint, setShowSetupHint] = useState(false);

  if (status === "authenticated") {
    return (
      <div className={`flex flex-wrap items-center gap-2.5 ${className}`}>
        <button
          type="button"
          onClick={() => router.push(redirectTo)}
          className={
            variant === "nav"
              ? "inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#dc143c] to-[#f472b6] px-3.5 py-2 text-xs font-semibold text-white shadow-md shadow-rose-700/30 transition hover:brightness-110 cursor-pointer"
              : "inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#dc143c] via-[#e11d48] to-[#f472b6] px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-rose-700/35 transition hover:brightness-110 active:scale-[0.98] cursor-pointer"
          }
        >
          <span>{variant === "nav" ? "Dashboard" : "Open BriefForge Dashboard"}</span>
          <ArrowRight className="h-4 w-4" />
        </button>

        <button
          type="button"
          disabled={signingOut}
          onClick={() => {
            setSigningOut(true);
            void logout().finally(() => setSigningOut(false));
          }}
          title={user ? `Sign out (${user.email})` : "Sign out"}
          className={
            variant === "nav"
              ? "inline-flex items-center gap-1.5 rounded-xl border border-pink-300/25 bg-[#14070c]/85 px-3 py-2 text-xs font-medium text-pink-100 transition hover:border-rose-400/50 hover:bg-rose-950/60 cursor-pointer"
              : "inline-flex items-center gap-2 rounded-xl border border-pink-300/30 bg-[#14070c]/85 px-4 py-3 text-sm font-medium text-pink-100 transition hover:border-rose-400/60 hover:bg-rose-950/60 cursor-pointer"
          }
        >
          <LogOut className="h-3.5 w-3.5 text-rose-400" />
          <span>{signingOut ? "Signing out…" : "Sign out"}</span>
        </button>
      </div>
    );
  }

  const handleAccessToken = async (accessToken: string) => {
    setError(null);
    setVerifying(true);
    try {
      await signInWithGoogleAccessToken(accessToken);
      router.push(redirectTo);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to verify Google Sign-In.");
      setVerifying(false);
    }
  };

  if (!GOOGLE_CLIENT_ID) {
    return (
      <div className={`space-y-2.5 ${className}`}>
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => {
              if (authBypass) {
                router.push(redirectTo);
              } else {
                setShowSetupHint((prev) => !prev);
              }
            }}
            className={
              variant === "nav"
                ? "inline-flex items-center gap-2 rounded-xl border border-pink-300/25 bg-[#14070c]/85 px-4 py-2 text-xs font-medium text-pink-100 transition hover:border-pink-300/50 cursor-pointer"
                : "inline-flex items-center gap-2.5 rounded-xl border border-pink-200/35 bg-gradient-to-r from-[#dc143c] to-[#f472b6] px-5 py-3 text-sm font-semibold text-white shadow-lg transition hover:brightness-110 active:scale-[0.98] cursor-pointer"
            }
          >
            <span className="flex h-5 w-5 items-center justify-center rounded-full bg-white p-0.5">
              <GoogleIcon />
            </span>
            <span>{authBypass ? "Enter Dashboard (Dev Bypass)" : "Sign in with Google"}</span>
            {authBypass ? <ArrowRight className="h-4 w-4" /> : null}
          </button>
        </div>
        {showSetupHint && variant === "hero" ? (
          <p className="max-w-md rounded-lg border border-pink-300/30 bg-rose-950/60 px-3.5 py-2.5 text-xs leading-relaxed text-pink-100">
            Google OAuth Client ID is not configured yet. Add{" "}
            <code className="font-mono text-pink-200">NEXT_PUBLIC_GOOGLE_CLIENT_ID</code> to{" "}
            <code className="font-mono text-pink-200">frontend/.env.local</code>.
          </p>
        ) : null}
      </div>
    );
  }

  return (
    <div className={`space-y-2.5 ${className}`}>
      <div className="flex flex-wrap items-center gap-3">
        <ConfiguredGoogleTrigger
          variant={variant}
          verifying={verifying}
          onStart={() => setError(null)}
          onSuccessToken={(token) => {
            void handleAccessToken(token);
          }}
          onErrorMessage={(msg) => {
            setVerifying(false);
            setError(msg);
          }}
        />

        {authBypass ? (
          <button
            type="button"
            onClick={() => router.push(redirectTo)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-pink-300/25 bg-[#14070c]/85 px-4 py-2.5 text-xs font-medium text-pink-100 backdrop-blur-md transition hover:border-pink-300/50 hover:bg-rose-950/60 cursor-pointer"
          >
            <span>Demo Bypass</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        ) : null}
      </div>

      {error ? (
        <p
          role="alert"
          className="max-w-md rounded-lg border border-rose-400/40 bg-rose-950/80 px-3.5 py-2 text-xs text-pink-100"
        >
          {error}
        </p>
      ) : null}
    </div>
  );
}
