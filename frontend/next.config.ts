/*
 * WHAT THIS FILE IS FOR
 *   Next.js build/runtime configuration for the BriefForge web app.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   `npm run dev` / `npm run build` (make frontend) -> Next.js loads this before compiling src/app.
 *
 * ON THE FRONTEND
 *   Nothing visible directly; affects how every page is built and served.
 */
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
