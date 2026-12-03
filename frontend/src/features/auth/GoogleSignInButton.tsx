/*
 * WHAT THIS FILE IS FOR
 *   Google Sign-In button using @react-oauth/google: sends the Google ID token to FastAPI
 *   POST /api/auth/google, handles loading / popup-cancelled / token-error states, and redirects
 *   to /dashboard on success. Includes a clean fallback when NEXT_PUBLIC_GOOGLE_CLIENT_ID is unset
 *   or NEXT_PUBLIC_AUTH_BYPASS=true.
 */
"use client";

import { GoogleLogin, GoogleOAuthProvider } from "@react-oauth/google";
import type { CredentialResponse } from "@react-oauth/google";
import { ArrowRight, Loader2 } from "lucide-react";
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

export function GoogleSignInButton({
  className = "",
  redirectTo = "/dashboard",
  variant = "hero",
}: GoogleSignInButtonProps) {
  const router = useRouter();
  const { status, authBypass, signInWithGoogleCredential } = useAuth();
  const [verifying, setVerifying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showSetupHint, setShowSetupHint] = useState(false);

  if (status === "authenticated") {
    return (
      <button
        type="button"
        onClick={() => router.push(redirectTo)}
        className={`inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 via-blue-500 to-cyan-400 px-6 py-3 text-sm font-semibold text-white shadow-lg shadow-blue-500/25 transition-all hover:brightness-110 active:scale-[0.98] cursor-pointer ${className}`}
      >
        <span>Open BriefForge Dashboard</span>
        <ArrowRight className="h-4 w-4" />
      </button>
    );
  }

  const handleSuccess = async (resp: CredentialResponse) => {
    if (!resp.credential) {
      setError("Google Sign-In did not return an ID token. Please try again.");
      return;
    }
    setError(null);
    setVerifying(true);
    try {
      await signInWithGoogleCredential(resp.credential);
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
                ? "inline-flex items-center gap-2 rounded-lg border border-white/15 bg-white/10 px-4 py-2 text-xs font-medium text-white backdrop-blur-md transition hover:bg-white/20 cursor-pointer"
                : "inline-flex items-center gap-2.5 rounded-xl border border-white/20 bg-white px-5 py-3 text-sm font-semibold text-slate-900 shadow-lg transition hover:bg-slate-100 active:scale-[0.98] cursor-pointer"
            }
          >
            <GoogleIcon />
            <span>{authBypass ? "Enter Dashboard (Dev Bypass)" : "Sign in with Google"}</span>
            {authBypass ? <ArrowRight className="h-4 w-4" /> : null}
          </button>
        </div>
        {showSetupHint && variant === "hero" ? (
          <p className="max-w-md rounded-lg border border-amber-400/30 bg-amber-500/10 px-3.5 py-2.5 text-xs leading-relaxed text-amber-200">
            Google OAuth Client ID is not configured yet. Add{" "}
            <code className="font-mono text-amber-100">NEXT_PUBLIC_GOOGLE_CLIENT_ID</code> to{" "}
            <code className="font-mono text-amber-100">frontend/.env.local</code> (or set{" "}
            <code className="font-mono text-amber-100">NEXT_PUBLIC_AUTH_BYPASS=true</code> for local
            offline demos).
          </p>
        ) : null}
      </div>
    );
  }

  return (
    <div className={`space-y-2.5 ${className}`}>
      <div className="flex flex-wrap items-center gap-3">
        {verifying ? (
          <div className="inline-flex items-center gap-2.5 rounded-xl border border-white/20 bg-white/10 px-5 py-2.5 text-sm font-medium text-white backdrop-blur-md">
            <Loader2 className="h-4 w-4 animate-spin" />
            <span>Verifying Google account…</span>
          </div>
        ) : (
          <GoogleOAuthProvider clientId={GOOGLE_CLIENT_ID}>
            <div className="overflow-hidden rounded-xl shadow-lg">
              <GoogleLogin
                onSuccess={(resp) => {
                  void handleSuccess(resp);
                }}
                onError={() => {
                  setError("Google Sign-In was cancelled or failed. Please try again.");
                }}
                theme="outline"
                size={variant === "nav" ? "medium" : "large"}
                shape="rectangular"
                text="signin_with"
                useOneTap={false}
              />
            </div>
          </GoogleOAuthProvider>
        )}

        {authBypass ? (
          <button
            type="button"
            onClick={() => router.push(redirectTo)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/10 px-4 py-2.5 text-xs font-medium text-slate-200 backdrop-blur-md transition hover:bg-white/20 cursor-pointer"
          >
            <span>Demo Bypass</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        ) : null}
      </div>

      {error ? (
        <p
          role="alert"
          className="max-w-md rounded-lg border border-rose-400/35 bg-rose-500/15 px-3.5 py-2 text-xs text-rose-200"
        >
          {error}
        </p>
      ) : null}
    </div>
  );
}
