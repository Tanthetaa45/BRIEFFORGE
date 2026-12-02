import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "BriefForge — Packaging Revision Brief",
  description:
    "Turn a packaging change-request email into a verified, designer-ready six-column revision brief.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full flex flex-col bg-slate-50 text-slate-900">
        {children}
      </body>
    </html>
  );
}
