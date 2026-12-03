/*
 * WHAT THIS FILE IS FOR
 *   Premium Home / Landing page for BriefForge (Crimson & Baby Pink theme):
 *   Space Grotesk + Plus Jakarta Sans + JetBrains Mono scoped typography, interactive Three.js
 *   3D packaging scene, GSAP ScrollTrigger & Framer Motion animations, distinct section partitions,
 *   live brief preview, and Google Sign-In CTA leading to /dashboard.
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
    title: "Reconcile & Ask Missing Info",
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
    tone: "bg-pink-400/15 text-pink-200 border-pink-300/35",
  },
  {
    element: "US net weight (oz / lb-oz)",
    current: "(none on pack)",
    next: "NET WT 21.16 OZ (1 LB 5.2 OZ) 600g",
    location: "Back panel, p.1",
    origin: "Implied · R-WEIGHT-02",
    tone: "bg-rose-500/15 text-rose-200 border-rose-400/35",
  },
  {
    element: "Servings per container",
    current: "8 servings per container",
    next: "about 7 servings per container",
    location: "Left panel, p.1",
    origin: "Implied · R-WEIGHT-03",
    tone: "bg-rose-500/15 text-rose-200 border-rose-400/35",
  },
  {
    element: "Ingredients — honey",
    current: "Honey (1%)",
    next: "Date Syrup (1%)",
    location: "Back panel, p.1",
    origin: "Requested + Sheet K1",
    tone: "bg-fuchsia-500/15 text-pink-200 border-pink-400/35",
  },
  {
    element: "'NO ADDED SUGAR' badge",
    current: "NO ADDED SUGAR",
    next: "Review with regulatory",
    location: "Top flap, p.1",
    origin: "Conflict · R-ING-06",
    tone: "bg-red-600/25 text-rose-200 border-rose-500/45",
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

function SectionHeader({
  index,
  eyebrow,
  title,
  description,
}: {
  index: string;
  eyebrow: string;
  title: string;
  description?: string;
}) {
  return (
    <div data-reveal className="max-w-2xl space-y-3">
      <div className="inline-flex items-center gap-2.5 rounded-full border border-pink-300/20 bg-rose-950/50 px-3 py-1">
        <span className={`${styles.monoText} text-[11px] font-semibold text-pink-200`}>
          {index}
        </span>
        <span className="h-3 w-px bg-pink-300/25" />
        <span className="text-[11px] font-semibold uppercase tracking-widest text-rose-300">
          {eyebrow}
        </span>
      </div>
      <h2 className={`${styles.displayHeading} text-3xl font-bold text-rose-50 sm:text-4xl`}>
        {title}
      </h2>
      {description ? (
        <p className="text-sm leading-relaxed text-pink-100/70 sm:text-base">{description}</p>
      ) : null}
    </div>
  );
}

export function LandingPage({ fontClassName = "" }: { fontClassName?: string }) {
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
            { y: 26, opacity: 0 },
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
    <div ref={rootRef} className={`${styles.landingRoot} ${fontClassName}`}>
      <CustomCursor />
      <div className={styles.ambientGlowTop} aria-hidden="true" />
      <div className={styles.ambientGrid} aria-hidden="true" />

      {/* Top Glass Navigation */}
      <header className="sticky top-0 z-40 border-b border-pink-200/10 bg-[#090407]/80 backdrop-blur-xl">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-3.5 sm:px-8">
          <a href="#top" className="flex items-center gap-2.5">
            <Image
              src="/briefforge-logo.png"
              alt="BriefForge logo"
              width={36}
              height={36}
              className="h-9 w-9 rounded-xl border border-pink-300/25 object-cover shadow-md shadow-rose-600/25"
              priority
            />
            <div>
              <span className={`${styles.displayHeading} block text-sm font-bold text-rose-50`}>
                BriefForge
              </span>
              <span className="block text-[11px] text-pink-200/65">
                Artwork Change-Request Copilot
              </span>
            </div>
          </a>

          <nav className="hidden items-center gap-7 text-xs font-medium text-pink-100/75 md:flex">
            <a href="#features" className="transition hover:text-pink-200">
              Features
            </a>
            <a href="#how-it-works" className="transition hover:text-pink-200">
              How it works
            </a>
            <a href="#preview" className="transition hover:text-pink-200">
              Brief Preview
            </a>
            <a href="#stack" className="transition hover:text-pink-200">
              Architecture
            </a>
          </nav>

          <GoogleSignInButton variant="nav" />
        </div>
      </header>

      {/* Hero Section with Interactive 3D Three.js Scene & Floating Cards */}
      <section id="top" className="relative overflow-hidden">
        <HeroCanvas />

        <div className="relative z-10 mx-auto max-w-6xl px-5 pb-20 pt-14 sm:px-8 sm:pb-24 sm:pt-20">
          <div className="grid grid-cols-1 items-center gap-10 lg:grid-cols-12">
            <motion.div
              initial={{ opacity: 0, y: 18 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6, ease: "easeOut" }}
              className="space-y-6 lg:col-span-7"
            >
              <div className="inline-flex items-center gap-2 rounded-full border border-pink-300/30 bg-[#14050a]/85 px-3.5 py-1.5 text-xs font-medium text-pink-200 backdrop-blur-md">
                <Zap className="h-3.5 w-3.5 text-rose-400" />
                <span>LangGraph Agent · Grounded PyMuPDF · 15-Rule Ripple Engine</span>
              </div>

              <h1 className={`${styles.displayHeading} text-4xl font-bold leading-[1.06] sm:text-6xl`}>
                <span className={styles.gradientText}>
                  Turn packaging emails into verified revision briefs.
                </span>
              </h1>

              <p className="max-w-xl text-base leading-relaxed text-pink-100/78 sm:text-lg">
                Brand managers write casual emails; print agencies need exact artwork coordinates.
                BriefForge locates every requested change on your PDF, uncovers the knock-on
                changes the email forgot, and locks nothing until a human approves.
              </p>

              <div className="flex flex-wrap items-start gap-4 pt-1">
                <GoogleSignInButton variant="hero" />

                <a
                  href="#how-it-works"
                  className={`${styles.magneticBtn} inline-flex items-center gap-2 rounded-xl border border-pink-300/25 bg-[#120509]/85 px-5 py-3 text-sm font-medium text-pink-100 backdrop-blur-md hover:border-pink-300/55 hover:bg-rose-950/60`}
                >
                  <span>See how it works</span>
                  <ArrowDown className="h-4 w-4 text-pink-300" />
                </a>
              </div>

              <div className="flex flex-wrap items-center gap-x-6 gap-y-2 pt-2 text-xs text-pink-200/75">
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-pink-300" />
                  Closed-world PDF element IDs
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-rose-400" />
                  Code-verified oz & servings math
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <Lock className="h-3.5 w-3.5 text-pink-300" />
                  Human sign-off & audit log
                </span>
              </div>
            </motion.div>

            {/* Right Column: Hero Showcase Cards over 3D Scene */}
            <motion.div
              initial={{ opacity: 0, y: 24 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.7, delay: 0.12, ease: "easeOut" }}
              className="space-y-4 lg:col-span-5"
            >
              <div className={`${styles.glassCard} rounded-2xl p-5`}>
                <div className="flex items-center justify-between gap-2">
                  <span className={`${styles.monoText} text-[11px] font-semibold uppercase tracking-wider text-pink-300`}>
                    STEP 01 · EMAIL → ARTWORK DIFF
                  </span>
                  <span className="rounded-full border border-rose-400/40 bg-rose-600/20 px-2.5 py-0.5 text-[10px] font-semibold text-pink-200">
                    Verbatim S1
                  </span>
                </div>
                <p className={`${styles.displayHeading} mt-2.5 text-base font-semibold text-rose-50`}>
                  Net Weight: 480g → 600g
                </p>
                <p className="mt-1 text-xs text-pink-100/70">
                  Located exact Back Panel text block (<code className={styles.monoText}>elem_042</code>) with zero guessed coordinates.
                </p>
              </div>

              <div className={`${styles.glassCard} rounded-2xl p-5`}>
                <div className="flex items-center justify-between gap-2">
                  <span className={`${styles.monoText} text-[11px] font-semibold uppercase tracking-wider text-rose-300`}>
                    STEP 02 · 15-RULE RIPPLE ENGINE
                  </span>
                  <span className="rounded-full border border-pink-300/35 bg-pink-400/15 px-2.5 py-0.5 text-[10px] font-semibold text-pink-200">
                    R-WEIGHT-02 / 03
                  </span>
                </div>
                <p className={`${styles.displayHeading} mt-2.5 text-base font-semibold text-rose-50`}>
                  NET WT 21.16 OZ (1 LB 5.2 OZ) · ~7 servings
                </p>
                <p className="mt-1 text-xs text-pink-100/70">
                  Automatic imperial conversion & serving count recomputed deterministically in Python code.
                </p>
              </div>

              <div className={`${styles.glassCard} rounded-2xl p-5`}>
                <div className="flex items-center justify-between gap-2">
                  <span className={`${styles.monoText} text-[11px] font-semibold uppercase tracking-wider text-pink-300`}>
                    STEP 03 · HUMAN SIGN-OFF GATE
                  </span>
                  <span className="rounded-full border border-rose-500/45 bg-rose-600/25 px-2.5 py-0.5 text-[10px] font-semibold text-rose-100">
                    4 Exports Ready
                  </span>
                </div>
                <p className={`${styles.displayHeading} mt-2.5 text-base font-semibold text-rose-50`}>
                  + 7 Do-Not-Change Guardrails Locked
                </p>
                <p className="mt-1 text-xs text-pink-100/70">
                  Barcodes, allergens & untouched panels stay protected across PDF, XLSX, CSV, and annotated PNG.
                </p>
              </div>
            </motion.div>
          </div>
        </div>
      </section>

      <div className={styles.sectionDivider} aria-hidden="true" />

      {/* Partition 1: Animated Stats Band */}
      <section className={`${styles.bandSurface} relative z-10`}>
        <div className="mx-auto grid max-w-6xl grid-cols-2 divide-y divide-pink-200/10 px-5 py-4 sm:px-8 lg:grid-cols-4 lg:divide-x lg:divide-y-0">
          {STATS.map((item) => (
            <div key={item.label} data-reveal className="px-4 py-6 lg:px-7">
              <div className={`${styles.displayHeading} flex items-baseline gap-1 text-3xl font-bold text-pink-100 sm:text-4xl`}>
                <span data-counter={item.target}>{item.target}</span>
              </div>
              <p className="mt-1 text-sm font-semibold text-rose-300">{item.label}</p>
              <p className="mt-0.5 text-xs text-pink-100/60">{item.detail}</p>
            </div>
          ))}
        </div>
      </section>

      <div className={styles.sectionDivider} aria-hidden="true" />

      {/* Partition 2: Features Grid */}
      <section id="features" className="relative z-10 mx-auto max-w-6xl px-5 py-20 sm:px-8">
        <SectionHeader
          index="01"
          eyebrow="Capabilities"
          title="Built so nothing slips to press."
          description="Every claim the model makes is re-checked against extracted PDF geometry and deterministic unit calculations before a designer ever sees it."
        />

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
                  <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-rose-400/35 bg-gradient-to-br from-rose-600/30 to-pink-400/15 text-pink-200">
                    <Icon className="h-5 w-5" />
                  </span>
                  <span className={`${styles.monoText} rounded-full border border-pink-300/20 bg-pink-500/10 px-2.5 py-0.5 text-[11px] font-medium text-pink-200`}>
                    {feat.badge}
                  </span>
                </div>
                <h3 className={`${styles.displayHeading} mt-5 text-base font-semibold text-rose-50`}>
                  {feat.title}
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-pink-100/68">{feat.description}</p>
              </article>
            );
          })}
        </div>
      </section>

      <div className={styles.sectionDivider} aria-hidden="true" />

      {/* Partition 3: How It Works (Tinted Pipeline Band) */}
      <section id="how-it-works" className={`${styles.bandSurface} relative z-10 py-20`}>
        <div className="mx-auto max-w-6xl px-5 sm:px-8">
          <SectionHeader
            index="02"
            eyebrow="LangGraph Two-Interrupt Pipeline"
            title="From raw email to locked brief in four steps."
          />

          <div className="relative mt-12">
            {/* Desktop Horizontal Connector Line */}
            <div
              aria-hidden="true"
              className="pointer-events-none absolute left-8 right-8 top-9 hidden h-px bg-gradient-to-r from-rose-500/40 via-pink-300/50 to-rose-500/40 lg:block"
            />
            <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
              {STEPS.map((s) => (
                <div key={s.step} data-reveal className={`${styles.glassCard} relative rounded-2xl p-6`}>
                  <span className={`${styles.monoText} inline-flex items-center rounded-full border border-pink-300/30 bg-[#090407] px-2.5 py-1 text-xs font-semibold text-pink-200`}>
                    STEP {s.step}
                  </span>
                  <h3 className={`${styles.displayHeading} mt-4 text-base font-semibold text-rose-50`}>
                    {s.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-pink-100/68">{s.detail}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>

      <div className={styles.sectionDivider} aria-hidden="true" />

      {/* Partition 4: Showcase / Live Brief Preview */}
      <section id="preview" className="relative z-10 mx-auto max-w-6xl px-5 py-20 sm:px-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <SectionHeader
            index="03"
            eyebrow="Sample Output · Dancing Fish 480g → 600g"
            title="Five email lines become 15 verified actions."
          />
          <span className={`${styles.monoText} rounded-lg border border-pink-300/20 bg-rose-950/40 px-3 py-1.5 text-xs text-pink-200`}>
            + 7 Do-Not-Change guardrails
          </span>
        </div>

        <div data-reveal className={`${styles.glassCard} mt-8 overflow-hidden rounded-2xl`}>
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-pink-200/15 bg-rose-950/35 px-6 py-3.5 text-xs text-pink-200/75">
            <span className={styles.monoText}>POST /sessions/sample → GET /analyze (SSE)</span>
            <span className="inline-flex items-center gap-1.5 text-pink-200">
              <span className="h-2 w-2 rounded-full bg-rose-400" />
              Verified against extracted PDF
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-pink-200/15 text-[11px] uppercase tracking-wider text-pink-200/60">
                  <th className="px-6 py-3.5 font-medium">Element</th>
                  <th className="px-6 py-3.5 font-medium">Current Value</th>
                  <th className="px-6 py-3.5 font-medium">New Value</th>
                  <th className="px-6 py-3.5 font-medium">Location</th>
                  <th className="px-6 py-3.5 font-medium">Origin / Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-pink-200/10">
                {PREVIEW_ROWS.map((row) => (
                  <tr key={row.element} className="transition hover:bg-rose-950/30">
                    <td className="px-6 py-3.5 font-medium text-rose-50">{row.element}</td>
                    <td className={`${styles.monoText} px-6 py-3.5 text-pink-100/70`}>{row.current}</td>
                    <td className={`${styles.monoText} px-6 py-3.5 text-pink-200`}>{row.next}</td>
                    <td className="px-6 py-3.5 text-pink-100/65">{row.location}</td>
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

      <div className={styles.sectionDivider} aria-hidden="true" />

      {/* Partition 5: Architecture + Bottom CTA */}
      <section id="stack" className={`${styles.bandSurface} relative z-10 py-20`}>
        <div className="mx-auto max-w-6xl px-5 sm:px-8">
          <div data-reveal className="space-y-6">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-widest text-pink-200/75">
              <Cpu className="h-4 w-4 text-rose-400" />
              <span>04 · Production Architecture</span>
            </div>
            <div className="flex flex-wrap gap-2.5">
              {TECH_STACK.map((tech) => (
                <span
                  key={tech}
                  className="rounded-xl border border-pink-300/20 bg-rose-950/40 px-3.5 py-2 text-xs font-medium text-pink-100"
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
              <h2 className={`${styles.displayHeading} text-2xl font-bold text-rose-50 sm:text-3xl`}>
                Ready to run a carton change request?
              </h2>
              <p className="text-sm leading-relaxed text-pink-100/75">
                Sign in with Google to open the BriefForge Dashboard and launch the Dancing Fish
                480g → 600g sample or upload your own artwork PDF.
              </p>
            </div>
            <GoogleSignInButton variant="hero" />
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="relative z-10 border-t border-pink-200/15 bg-[#060204]">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 py-6 text-xs text-pink-200/55 sm:px-8">
          <span>BriefForge · Artwork Change-Request Copilot</span>
          <span>NIT Rourkela · Esko AIForge Hackathon</span>
        </div>
      </footer>
    </div>
  );
}
