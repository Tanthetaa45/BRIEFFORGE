/*
 * WHAT THIS FILE IS FOR
 *   Backend base URL (NEXT_PUBLIC_API_BASE_URL or NEXT_PUBLIC_API_URL, default http://localhost:8000) and the apiUrl() helper.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Read by lib/api.ts.
 *
 * ON THE FRONTEND
 *   Nothing visible; points the app at the backend.
 */
export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  "http://localhost:8000"
).replace(/\/+$/, "");

export function apiUrl(path: string): string {
  const normalized = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE_URL}${normalized}`;
}
