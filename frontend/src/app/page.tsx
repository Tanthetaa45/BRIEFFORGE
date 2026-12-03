/*
 * WHAT THIS FILE IS FOR
 *   Home route `/`: loads editorial landing fonts (Space Grotesk, Plus Jakarta Sans, JetBrains Mono)
 *   scoped strictly to the LandingPage wrapper, leaving the Dashboard's Geist fonts untouched.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Next.js App Router route `/` -> LandingPage (features/landing) with the landing fonts as CSS variables.
 *
 * ON THE FRONTEND
 *   The public landing page with the 3D carton and the Google Sign-In button that leads to /dashboard.
 */
import { JetBrains_Mono, Plus_Jakarta_Sans, Space_Grotesk } from "next/font/google";
import { LandingPage } from "@/features/landing/LandingPage";

const landingDisplay = Space_Grotesk({
  subsets: ["latin"],
  weight: ["500", "600", "700"],
  variable: "--font-landing-display",
});

const landingSans = Plus_Jakarta_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-landing-sans",
});

const landingMono = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-landing-mono",
});

export default function HomePage() {
  return (
    <LandingPage
      fontClassName={`${landingDisplay.variable} ${landingSans.variable} ${landingMono.variable}`}
    />
  );
}
