/*
 * WHAT THIS FILE IS FOR
 *   TypeScript definitions for decoupled Google Sign-In state and backend responses.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Shared across src/features/auth/*, src/features/landing/*, and AppShell.
 *
 * ON THE FRONTEND
 *   Nothing visible; the shape of the signed-in user (name, email, picture) shown in the header.
 */
export interface AuthUser {
  id: string;
  email: string;
  name: string;
  picture?: string;
}

export type AuthStatus = "loading" | "authenticated" | "unauthenticated";

export interface GoogleAuthResponse {
  token: string;
  expires_at: string;
  user: AuthUser;
}
