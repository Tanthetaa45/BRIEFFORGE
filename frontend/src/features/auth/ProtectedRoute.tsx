/*
 * WHAT THIS FILE IS FOR
 *   Client-side route guard for Dashboard pages (/dashboard and /sessions/[sessionId]).
 *   Redirects unauthenticated users to "/" while allowing NEXT_PUBLIC_AUTH_BYPASS=true in dev.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Wraps app/dashboard/page.tsx and app/sessions/[sessionId]/page.tsx; reads status from AuthContext.
 *
 * ON THE FRONTEND
 *   'Checking your session…' while loading, then either the page or a redirect to the landing page.
 */
"use client";

import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import type { ReactNode } from "react";
import { useAuth } from "./AuthContext";

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { status, authBypass } = useAuth();

  useEffect(() => {
    if (!authBypass && status === "unauthenticated") {
      router.replace("/");
    }
  }, [authBypass, status, router]);

  if (authBypass) {
    return <>{children}</>;
  }

  if (status === "loading" || status === "unauthenticated") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-app text-sm text-ink-secondary">
        <div className="flex items-center gap-2.5 rounded-xl border border-line bg-surface px-5 py-3.5 shadow-sm">
          <Loader2 className="h-4 w-4 animate-spin text-accent-text" />
          <span>
            {status === "loading"
              ? "Checking your session…"
              : "Redirecting to BriefForge Home…"}
          </span>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
