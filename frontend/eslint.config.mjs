/*
 * WHAT THIS FILE IS FOR
 *   Lint rules for the frontend (Next.js core-web-vitals + TypeScript presets).
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   `npm run lint` -> ESLint reads this file -> checks every file under frontend/src.
 *
 * ON THE FRONTEND
 *   Nothing visible; keeps the code the UI is built from consistent.
 */
import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
  ]),
]);

export default eslintConfig;
