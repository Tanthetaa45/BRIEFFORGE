/*
 * WHAT THIS FILE IS FOR
 *   Home route `/`: renders the decoupled 3D Landing Page and Google Sign-In entry point.
 *   The original Upload dashboard lives at `/dashboard`.
 */
import { LandingPage } from "@/features/landing/LandingPage";

export default function HomePage() {
  return <LandingPage />;
}
