/*
 * WHAT THIS FILE IS FOR
 *   Root layout of the Next.js app: <html>/<body>, fonts, page metadata, the no-flash theme script,
 *   and the ThemeProvider + AuthProvider + SessionProvider that every page shares.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Next.js App Router wraps every route (`/` landing, `/dashboard` upload, `/sessions/[sessionId]`) in this layout.
 *
 * ON THE FRONTEND
 *   The browser tab title and the theme being correct from the first paint.
 */
import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { AuthProvider } from "@/features/auth/AuthContext";
import { SessionProvider } from "@/lib/session-context";
import { THEME_INIT_SCRIPT } from "@/lib/theme";
import { ThemeProvider } from "@/lib/theme-context";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "BriefForge — Artwork Change-Request Copilot",
  description:
    "Turn packaging change-request emails and artwork PDFs into verified, designer-ready revision briefs.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body className="min-h-full bg-app text-ink">
        <ThemeProvider>
          <AuthProvider>
            <SessionProvider>{children}</SessionProvider>
          </AuthProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
