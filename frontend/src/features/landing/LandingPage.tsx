/*
 * WHAT THIS FILE IS FOR
 *   Premium Home / Landing page for BriefForge: interactive Three.js 3D hero scene (lazy-loaded),
 *   GSAP ScrollTrigger & Framer Motion scroll animations, animated metrics, feature showcase,
 *   live revision-brief preview, tech stack, and Google Sign-In CTA leading to /dashboard.
 */
"use client";

import { motion } from "framer-motion";
import {
  ArrowDown,
  CheckCircle2,
  Cpu,
  FileCheck2,
  FileSpreadsheet,
  GitBranch,
  Lock,
  ScanSearch,
  ShieldCheck,
  Sparkles,
  Zap,
} from "lucide-react";
import dynamic from "next/dynamic";
import Image from "next/image";
import { useEffect, useRef } from "react";
import { GoogleSignInButton } from "@/features/auth/GoogleSignInButton";
import { CustomCursor } from "./CustomCursor";
import styles from "./landing.module.css";

const HeroCanvas = dynamic(
  () => import("./HeroCanvas").then((mod) => mod.HeroCanvas),
  { ssr: false },
);

interface StatItem {
  target: number;
  prefix?: string;
  suffix?: string;
  label: string;
  detail: string;
}

const STATS: StatItem[] = [
  { target: 15, label: "Ripple Rules", detail: "Editable YAML packaging knowledge" },
  { target: 6, label: "Brief Columns", detail: "Designer-ready revision contract" },
  { target: 0, label: "Invented Coords", detail: "Closed-world PDF element IDs" },
  { target: 4, label: "Export Formats", detail: "PDF, XLSX, CSV & annotated PNG" },
];

const FEATURES = [
  {
    icon: ScanSearch,
    title: "Deterministic PDF Grounding",
    description:
      "PyMuPDF extracts exact strings, font sizes, fold-line panels, and vector barcodes. Every current value and bounding box comes strictly from the artwork.",
    badge: "Closed-World IDs",
  },
  {
    icon: Sparkles,
    title: "Atomic Email Parsing",
    description:
      "Splits informal brand-manager emails into numbered sentences (S1..Sn) and atomic change items, post-checked so every quote is a verbatim substring.",
    badge: "Verbatim Trace",
  },
  {
    icon: GitBranch,
    title: "15-Rule Ripple Engine",
    description:
      "Uncovers what the email forgot — dual US oz/lb-oz statements, servings math in code, ingredient weight order, lab sugar TBDs, and claim conflicts.",
    badge: "Code Maths",
  },
  {
    icon: FileSpreadsheet,
    title: "Tri-Source Reconciliation",
    description:
      "Cross-checks email vs. artwork PDF vs. optional XLSX content sheet to catch mismatches (like Honey 9% vs. 1%) before press.",
    badge: "Conflict Cards",
  },
  {
    icon: ShieldCheck,
    title: "Human-in-the-Loop Verifier",
    description:
      "Accept, edit, or reject every row with live artwork zoom and audit-logged decisions. Finalize stays locked while any row is pending.",
    badge: "Audit Trail",
  },
  {
    icon: FileCheck2,
    title: "Designer-Ready Deliverables",
    description:
      "Exports a six-column revision brief PDF, tracking XLSX/CSV, grouped Do-Not-Change guardrails, and numbered annotated artwork PNGs.",
    badge: "4 Exports",
  },
];

const STEPS = [
  {
    step: "01",
    title: "Extract Artwork & Sheet",
    detail: "Reads live PDF text, panels, vector barcodes, and optional XLSX master copy with zero coordinate guessing.",
  },
  {
    step: "02",
    title: "Locate & Propagate Ripple",
    detail: "Finds every occurrence across panels (exact → RapidFuzz → 8B tie-break) and triggers 15 packaging ripple rules.",
  },
  {
    step: "03",
    title: "Reconcile & Ask Only Missing Info",
    detail: "LangGraph pauses at conflicts & up to 6 targeted questions with sensible defaults — skipping never blocks.",
  },
  {
    step: "04",
    title: "Review, Verify & Export",
    detail: "Code verifier re-checks every number and current value before unlocking PDF, XLSX, CSV, and annotated PNG.",
  },
];

const PREVIEW_ROWS = [
  {
    element: "Net weight statement",
    current: "480g",
    next: "600g",
    location: "Back panel, p.1",
    origin: "Requested",
    tone: "bg-emerald-500/15 text-emerald-300 border-emerald-400/30",
  },
  {
    element: "US net weight (oz / lb-oz)",
    current: "(none on pack)",
    next: "NET WT 21.16 OZ (1 LB 5.2 OZ) 600g",
    location: "Back panel, p.1",
    origin: "Implied · R-WEIGHT-02",
    tone: "bg-sky-500/15 text-sky-300 border-sky-400/30",
  },
  {
    element: "Servings per container",
    current: "8 servings per container",
    next: "about 7 servings per container",
    location: "Left panel, p.1",
    origin: "Implied · R-WEIGHT-03",
    tone: "bg-sky-500/15 text-sky-300 border-sky-400/30",
  },
  {
    element: "Ingredients — honey",
    current: "Honey (1%)",
    next: "Date Syrup (1%)",
    location: "Back panel, p.1",
    origin: "Requested + Sheet K1",
    tone: "bg-amber-500/15 text-amber-300 border-amber-400/30",
  },
  {
    element: "'NO ADDED SUGAR' badge",
    current: "NO ADDED SUGAR",
    next: "Review with regulatory",
    location: "Top flap, p.1",
    origin: "Conflict · R-ING-06",
    tone: "bg-rose-500/15 text-rose-300 border-rose-400/30",
  },
];

const TECH_STACK = [
  "Next.js 16 + React 19",
  "Three.js WebGL",
  "GSAP + Framer Motion",
  "FastAPI + SSE",
  "LangGraph State Machine",
  "PyMuPDF + RapidFuzz",
  "Gemini / Groq + Offline Cache",
  "SQLite + Alembic",
];

export function LandingPage() {
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced || !rootRef.current) return;

    let ctx: { revert: () => void } | null = null;
    let active = true;

    async function initScrollAnimations() {
      const gsapMod = await import("gsap");
      const stMod = await import("gsap/ScrollTrigger");
      if (!active || !rootRef.current) return;

      const gsap = gsapMod.gsap;
      const ScrollTrigger = stMod.ScrollTrigger;
      gsap.registerPlugin(ScrollTrigger);

      ctx = gsap.context(() => {
        gsap.utils.toArray<HTMLElement>("[data-reveal]").forEach((el) => {
          gsap.fromTo(
            el,
            { y: 28, opacity: 0 },
            {
              y: 0,
              opacity: 1,
              duration: 0.72,
              ease: "power3.out",
              scrollTrigger: {
                trigger: el,
                start: "top 86%",
                once: true,
              },
            },
          );
        });

        gsap.utils.toArray<HTMLElement>("[data-counter]").forEach((el) => {
          const target = Number(el.dataset.counter ?? "0");
          const obj = { val: 0 };
          gsap.to(obj, {
            val: target,
            duration: 1.2,
            ease: "power2.out",
            scrollTrigger: {
              trigger: el,
              start: "top 88%",
              once: true,
            },
            onUpdate: () => {
              el.textContent = String(Math.round(obj.val));
            },
          });
        });
      }, rootRef);
    }

    void initScrollAnimations();

    return () => {
      active = false;
      ctx?.revert();
    };
  }, []);

  return (
    <div ref={rootRef} className={styles.landingRoot}>
      <CustomCursor />
      <div className={styles.ambientGlowTop} aria-hidden="true" />
      <div className={styles.ambientGrid} aria-hidden="true" />

      {/* Top Glass Navigation */}
      <header className="sticky top-0 z-40 border-b border-white/10 bg-[#050814]/75 backdrop-blur-xl">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-3.5 sm:px-8">
          <a href="#top" className="flex items-center gap-2.5">
            <Image
              src="/briefforge-logo.png"
              alt="BriefForge logo"
              width={36}
              height={36}
              className="h-9 w-9 rounded-xl border border-white/15 object-cover shadow-md shadow-blue-500/30"
              priority
            />
            <div>
              <span className="block text-sm font-semibold tracking-tight text-white">
                BriefForge
              </span>
              <span className="block text-[11px] text-slate-400">
                Artwork Change-Request Copilot
              </span>
            </div>
          </a>

          <nav className="hidden items-center gap-7 text-xs font-medium text-slate-300 md:flex">
            <a href="#features" className="transition hover:text-white">
              Features
            </a>
            <a href="#how-it-works" className="transition hover:text-white">
              How it works
            </a>
            <a href="#preview" className="transition hover:text-white">
              Brief Preview
            </a>
            <a href="#stack" className="transition hover:text-white">
              Architecture
            </a>
          </nav>

          <GoogleSignInButton variant="nav" />
        </div>
      </header>

      {/* Hero Section with Interactive 3D Three.js Scene */}
      <section id="top" className="relative overflow-hidden border-b border-white/10">
        <HeroCanvas />

        <div className="relative z-10 mx-auto max-w-6xl px-5 pb-20 pt-16 sm:px-8 sm:pb-28 sm:pt-24">
          <motion.div
            initial={{ opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, ease: "easeOut" }}
            className="max-w-2xl space-y-7"
          >
            <div className="inline-flex items-center gap-2 rounded-full border border-cyan-400/25 bg-cyan-500/10 px-3.5 py-1.5 text-xs font-medium text-cyan-200 backdrop-blur-md">
              <Zap className="h-3.5 w-3.5 text-cyan-300" />
              <span>LangGraph Agent · Grounded PyMuPDF · 15-Rule Ripple Engine</span>
            </div>

            <h1 className="text-4xl font-semibold tracking-tight leading-[1.08] sm:text-6xl">
              <span className={styles.gradientText}>
                Turn packaging emails into verified revision briefs.
              </span>
            </h1>

            <p className="text-base leading-relaxed text-slate-300 sm:text-lg">
              Brand managers write casual emails; print agencies need exact artwork coordinates.
              BriefForge locates every requested change on your PDF, uncovers the knock-on
              changes the email forgot, and locks nothing until a human approves.
            </p>

            <div className="flex flex-wrap items-start gap-4 pt-1">
              <GoogleSignInButton variant="hero" />

              <a
                href="#how-it-works"
                className={`${styles.magneticBtn} inline-flex items-center gap-2 rounded-xl border border-white/15 bg-white/5 px-5 py-3 text-sm font-medium text-slate-200 backdrop-blur-md hover:border-white/30 hover:bg-white/10`}
              >
                <span>See how it works</span>
                <ArrowDown className="h-4 w-4 text-cyan-300" />
              </a>
            </div>

            <div className="flex flex-wrap items-center gap-x-6 gap-y-2 pt-2 text-xs text-slate-400">
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                Closed-world PDF element IDs
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                Code-verified oz & servings math
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Lock className="h-3.5 w-3.5 text-sky-400" />
                Human sign-off & audit log
              </span>
            </div>
          </motion.div>
        </div>
      </section>

      {/* Animated Stats Strip */}
      <section className="relative z-10 border-b border-white/10 bg-slate-950/50 backdrop-blur-md">
        <div className="mx-auto grid max-w-6xl grid-cols-2 gap-6 px-5 py-10 sm:px-8 lg:grid-cols-4">
          {STATS.map((item) => (
            <div
              key={item.label}
              data-reveal
              className="rounded-2xl border border-white/10 bg-white/[0.03] px-5 py-4"
            >
              <div className="flex items-baseline gap-1 text-3xl font-semibold tracking-tight text-white sm:text-4xl">
                <span data-counter={item.target}>{item.target}</span>
              </div>
              <p className="mt-1 text-sm font-medium text-sky-200">{item.label}</p>
              <p className="mt-0.5 text-xs text-slate-400">{item.detail}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Features Grid */}
      <section id="features" className="relative z-10 mx-auto max-w-6xl px-5 py-20 sm:px-8">
        <div data-reveal className="max-w-2xl space-y-3">
          <p className="text-xs font-semibold uppercase tracking-widest text-cyan-300">
            The LLM Proposes · Deterministic Code Verifies
          </p>
          <h2 className="text-3xl font-semibold tracking-tight text-white sm:text-4xl">
            Built so nothing slips to press.
          </h2>
          <p className="text-sm leading-relaxed text-slate-400 sm:text-base">
            Every claim the model makes is re-checked against extracted PDF geometry and
            deterministic unit calculations before a designer ever sees it.
          </p>
        </div>

        <div className="mt-12 grid grid-cols-1 gap-5 md:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((feat) => {
            const Icon = feat.icon;
            return (
              <article
                key={feat.title}
                data-reveal
                className={`${styles.glassCard} rounded-2xl p-6`}
              >
                <div className="flex items-center justify-between gap-3">
                  <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-sky-400/30 bg-sky-500/15 text-sky-300">
                    <Icon className="h-5 w-5" />
                  </span>
                  <span className="rounded-full border border-white/10 bg-white/5 px-2.5 py-0.5 text-[11px] font-medium text-slate-300">
                    {feat.badge}
                  </span>
                </div>
                <h3 className="mt-5 text-base font-semibold text-white">{feat.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-400">{feat.description}</p>
              </article>
            );
          })}
        </div>
      </section>

      {/* How It Works */}
      <section
        id="how-it-works"
        className="relative z-10 border-y border-white/10 bg-slate-950/40 py-20"
      >
        <div className="mx-auto max-w-6xl px-5 sm:px-8">
          <div data-reveal className="max-w-2xl space-y-3">
            <p className="text-xs font-semibold uppercase tracking-widest text-indigo-300">
              LangGraph Two-Interrupt Pipeline
            </p>
            <h2 className="text-3xl font-semibold tracking-tight text-white sm:text-4xl">
              From raw email to locked brief in four steps.
            </h2>
          </div>

          <div className="mt-12 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {STEPS.map((s) => (
              <div key={s.step} data-reveal className={`${styles.glassCard} rounded-2xl p-6`}>
                <span className="font-mono text-xs font-semibold text-cyan-300">STEP {s.step}</span>
                <h3 className="mt-3 text-base font-semibold text-white">{s.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-400">{s.detail}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Showcase / Live Brief Preview */}
      <section id="preview" className="relative z-10 mx-auto max-w-6xl px-5 py-20 sm:px-8">
        <div data-reveal className="flex flex-wrap items-end justify-between gap-4">
          <div className="max-w-xl space-y-2">
            <p className="text-xs font-semibold uppercase tracking-widest text-emerald-300">
              Sample Output · Dancing Fish Berry Crunch 480g → 600g
            </p>
            <h2 className="text-3xl font-semibold tracking-tight text-white">
              Five email lines become 15 verified actions.
            </h2>
          </div>
          <span className="rounded-lg border border-white/10 bg-white/5 px-3 py-1.5 font-mono text-xs text-slate-300">
            + 7 Do-Not-Change guardrails
          </span>
        </div>

        <div data-reveal className={`${styles.glassCard} mt-8 overflow-hidden rounded-2xl`}>
          <div className="flex items-center justify-between border-b border-white/10 px-6 py-3.5 text-xs text-slate-400">
            <span className="font-mono">POST /sessions/sample → GET /analyze (SSE)</span>
            <span className="inline-flex items-center gap-1.5 text-emerald-300">
              <span className="h-2 w-2 rounded-full bg-emerald-400" />
              Verified against extracted PDF
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-white/10 text-[11px] uppercase tracking-wider text-slate-400">
                  <th className="px-6 py-3.5 font-medium">Element</th>
                  <th className="px-6 py-3.5 font-medium">Current Value</th>
                  <th className="px-6 py-3.5 font-medium">New Value</th>
                  <th className="px-6 py-3.5 font-medium">Location</th>
                  <th className="px-6 py-3.5 font-medium">Origin / Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/5">
                {PREVIEW_ROWS.map((row) => (
                  <tr key={row.element} className="transition hover:bg-white/[0.03]">
                    <td className="px-6 py-3.5 font-medium text-white">{row.element}</td>
                    <td className="px-6 py-3.5 font-mono text-slate-300">{row.current}</td>
                    <td className="px-6 py-3.5 font-mono text-cyan-200">{row.next}</td>
                    <td className="px-6 py-3.5 text-slate-400">{row.location}</td>
                    <td className="px-6 py-3.5">
                      <span
                        className={`inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${row.tone}`}
                      >
                        {row.origin}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* Tech Stack + Bottom CTA */}
      <section id="stack" className="relative z-10 mx-auto max-w-6xl px-5 pb-24 sm:px-8">
        <div data-reveal className="space-y-6">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-widest text-slate-400">
            <Cpu className="h-4 w-4 text-sky-400" />
            <span>Production Architecture</span>
          </div>
          <div className="flex flex-wrap gap-2.5">
            {TECH_STACK.map((tech) => (
              <span
                key={tech}
                className="rounded-xl border border-white/10 bg-white/[0.04] px-3.5 py-2 text-xs font-medium text-slate-200"
              >
                {tech}
              </span>
            ))}
          </div>
        </div>

        <div
          data-reveal
          className={`${styles.glassCard} mt-14 flex flex-col items-start justify-between gap-6 rounded-3xl p-8 sm:flex-row sm:items-center sm:p-10`}
        >
          <div className="max-w-xl space-y-2">
            <h2 className="text-2xl font-semibold tracking-tight text-white sm:text-3xl">
              Ready to run a carton change request?
            </h2>
            <p className="text-sm leading-relaxed text-slate-300">
              Sign in with Google to open the BriefForge Dashboard and launch the Dancing Fish
              480g → 600g sample or upload your own artwork PDF.
            </p>
          </div>
          <GoogleSignInButton variant="hero" />
        </div>
      </section>

      {/* Footer */}
      <footer className="relative z-10 border-t border-white/10 bg-[#04060f]">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 py-6 text-xs text-slate-500 sm:px-8">
          <span>BriefForge · Artwork Change-Request Copilot</span>
          <span>NIT Rourkela · Esko AIForge Hackathon</span>
        </div>
      </footer>
    </div>
  );
}
