/*
 * WHAT THIS FILE IS FOR
 *   Home / Landing page for BriefForge:
 *   Dual Dark (Obsidian Black + Crimson + Baby Pink) and Light (Intense Baby Pink + Crimson + Black),
 *   shared ThemeToggle in navbar, interactive 3D packaging carton mesh, GSAP + Framer Motion reveals,
 *   concise sections, live brief preview, and always-visible Google Sign-In CTA leading to /dashboard.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Rendered by app/page.tsx (`/`); uses HeroCanvas, CustomCursor, GoogleSignInButton, ThemeToggle and
 *   landing.module.css; reads AuthContext to switch between Sign in and Open Dashboard.
 *
 * ON THE FRONTEND
 *   The whole landing page: hero, how-it-works sections, brief preview, sign-in calls to action.
 */
"use client";

import { motion } from "framer-motion";
import {
  ArrowDown,
  CheckCircle2,
  FileCheck2,
  GitBranch,
  Lock,
  ScanSearch,
  ShieldCheck,
  Zap,
} from "lucide-react";
import dynamic from "next/dynamic";
import Image from "next/image";
import { useEffect, useRef } from "react";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { GoogleSignInButton } from "@/features/auth/GoogleSignInButton";
import { CustomCursor } from "./CustomCursor";
import styles from "./landing.module.css";

const HeroCanvas = dynamic(
  () => import("./HeroCanvas").then((mod) => mod.HeroCanvas),
  { ssr: false },
);

const STATS = [
  { target: 15, label: "Ripple Rules", detail: "Editable YAML packaging rules" },
  { target: 6, label: "Brief Columns", detail: "Designer revision contract" },
  { target: 0, label: "Invented Coords", detail: "Closed-world PDF IDs" },
  { target: 4, label: "Export Formats", detail: "PDF, XLSX, CSV & PNG" },
];

const FEATURES = [
  {
    icon: ScanSearch,
    title: "Grounded PDF Extraction",
    description:
      "PyMuPDF reads live artwork strings, panels, and barcodes directly from your packaging PDF — zero guessed coordinates.",
    badge: "Closed-World IDs",
  },
  {
    icon: GitBranch,
    title: "15-Rule Ripple Engine",
    description:
      "Detects knock-on changes emails miss: dual oz/lb-oz weights, serving counts in Python code, and lab-test TBDs.",
    badge: "Code Maths",
  },
  {
    icon: ShieldCheck,
    title: "Human-in-the-Loop Verifier",
    description:
      "Reconciles email vs. PDF vs. optional content sheet with side-by-side conflicts and human approval before lock.",
    badge: "Audit Trail",
  },
  {
    icon: FileCheck2,
    title: "4 Designer Deliverables",
    description:
      "Exports a six-column brief PDF, tracking XLSX/CSV, grouped Do-Not-Change guardrails, and numbered artwork PNGs.",
    badge: "Press Ready",
  },
];

const STEPS = [
  {
    step: "01",
    title: "Upload Artwork & Email",
    detail: "Reads live PDF panels, barcodes, and optional XLSX master copy.",
  },
  {
    step: "02",
    title: "Locate & Propagate Ripple",
    detail: "Matches pack items and runs 15 packaging rules across panels.",
  },
  {
    step: "03",
    title: "Resolve & Verify",
    detail: "Highlights mismatches and code-verifies every unit conversion.",
  },
  {
    step: "04",
    title: "Approve & Export",
    detail: "Locks sign-off and generates PDF, XLSX, CSV, and annotated PNG.",
  },
];

const PREVIEW_ROWS = [
  {
    element: "Net weight statement",
    current: "480g",
    next: "600g",
    location: "Back panel, p.1",
    origin: "Requested",
  },
  {
    element: "US net weight (oz / lb-oz)",
    current: "(none on pack)",
    next: "NET WT 21.16 OZ (1 LB 5.2 OZ) 600g",
    location: "Back panel, p.1",
    origin: "Implied · R-WEIGHT-02",
  },
  {
    element: "Servings per container",
    current: "8 servings per container",
    next: "about 7 servings per container",
    location: "Left panel, p.1",
    origin: "Implied · R-WEIGHT-03",
  },
  {
    element: "'NO ADDED SUGAR' badge",
    current: "NO ADDED SUGAR",
    next: "Review with regulatory",
    location: "Top flap, p.1",
    origin: "Conflict · R-ING-06",
  },
];

function SectionHeader({
  index,
  eyebrow,
  title,
}: {
  index: string;
  eyebrow: string;
  title: string;
}) {
  return (
    <div data-reveal className="max-w-2xl space-y-2.5">
      <div className={`${styles.landingPill} inline-flex items-center gap-2.5 rounded-full px-3 py-1`}>
        <span className={`${styles.monoText} text-[11px] font-semibold`}>{index}</span>
        <span className="h-3 w-px bg-rose-400/40" />
        <span className="text-[11px] font-semibold uppercase tracking-widest text-accent-text">
          {eyebrow}
        </span>
      </div>
      <h2 className={`${styles.displayHeading} ${styles.landingHeadingText} text-3xl font-bold sm:text-4xl`}>
        {title}
      </h2>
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
            { y: 22, opacity: 0 },
            {
              y: 0,
              opacity: 1,
              duration: 0.65,
              ease: "power3.out",
              scrollTrigger: {
                trigger: el,
                start: "top 88%",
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
            duration: 1.1,
            ease: "power2.out",
            scrollTrigger: {
              trigger: el,
              start: "top 90%",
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

      {/* Top Glass Navigation with ThemeToggle & Google Sign-In */}
      <header className={`${styles.navHeader} sticky top-0 z-40 backdrop-blur-xl`}>
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-5 py-3.5 sm:px-8">
          <a href="#top" className="flex items-center gap-2.5 min-w-0">
            <Image
              src="/briefforge-logo.png"
              alt="BriefForge logo"
              width={36}
              height={36}
              className="h-9 w-9 shrink-0 rounded-xl border border-rose-400/35 object-cover shadow-md shadow-rose-600/20"
              priority
            />
            <div className="min-w-0">
              <span className={`${styles.displayHeading} ${styles.landingHeadingText} block truncate text-sm font-bold`}>
                BriefForge
              </span>
              <span className={`${styles.landingMutedText} block truncate text-[11px]`}>
                Artwork Change Copilot
              </span>
            </div>
          </a>

          <nav className={`${styles.landingBodyText} hidden items-center gap-7 text-xs font-medium md:flex`}>
            <a href="#features" className="transition hover:text-accent-text">
              Capabilities
            </a>
            <a href="#how-it-works" className="transition hover:text-accent-text">
              Workflow
            </a>
            <a href="#preview" className="transition hover:text-accent-text">
              Sample Brief
            </a>
          </nav>

          <div className="flex items-center gap-2.5 shrink-0">
            <ThemeToggle variant="compact" />
            <GoogleSignInButton variant="nav" />
          </div>
        </div>
      </header>

      {/* Hero Section with Interactive 3D Packaging Carton */}
      <section id="top" className="relative overflow-hidden">
        <HeroCanvas />

        <div className="relative z-10 mx-auto max-w-6xl px-5 pb-16 pt-12 sm:px-8 sm:pb-20 sm:pt-16">
          <div className="grid grid-cols-1 items-center gap-10 lg:grid-cols-12">
            <motion.div
              initial={{ opacity: 0, y: 18 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.55, ease: "easeOut" }}
              className="space-y-6 lg:col-span-7"
            >
              <div className={`${styles.landingPill} inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-medium backdrop-blur-md`}>
                <Zap className="h-3.5 w-3.5 text-rose-500" />
                <span>LangGraph Agent · Grounded PyMuPDF · 15-Rule Ripple Engine</span>
              </div>

              <h1 className={`${styles.displayHeading} text-4xl font-bold leading-[1.06] sm:text-6xl`}>
                <span className={styles.gradientText}>
                  Turn packaging emails into verified revision briefs.
                </span>
              </h1>

              <p className={`${styles.landingBodyText} max-w-xl text-base leading-relaxed sm:text-lg`}>
                Locate every requested edit on your carton PDF, catch knock-on unit & label
                ripples automatically, and lock deliverables only after human sign-off.
              </p>

              <div className="flex flex-wrap items-start gap-3.5 pt-1">
                <GoogleSignInButton variant="hero" />

                <a
                  href="#preview"
                  className={`${styles.magneticBtn} ${styles.landingPill} inline-flex items-center gap-2 rounded-xl px-5 py-3 text-sm font-medium backdrop-blur-md hover:border-rose-500/60`}
                >
                  <span>Sample Output</span>
                  <ArrowDown className="h-4 w-4 text-accent-text" />
                </a>
              </div>

              <div className={`${styles.landingMutedText} flex flex-wrap items-center gap-x-5 gap-y-2 pt-1 text-xs font-medium`}>
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-accent-text" />
                  Zero guessed coordinates
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <Lock className="h-3.5 w-3.5 text-accent-text" />
                  Human approval gate
                </span>
              </div>
            </motion.div>

            {/* Right Column: Unobstructed Interactive 3D Packaging Carton */}
            <div className="flex min-h-[260px] flex-col items-end justify-end lg:col-span-5 lg:min-h-[400px]">
              <div className={`${styles.landingPill} inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-[11px] font-medium backdrop-blur-md`}>
                <span className="h-2 w-2 rounded-full bg-rose-500" />
                <span className={styles.monoText}>3D Packaging Carton · Interactive Dieline</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      <div className={styles.sectionDivider} aria-hidden="true" />

      {/* Animated Stats Band */}
      <section className={`${styles.bandSurface} relative z-10`}>
        <div className="mx-auto grid max-w-6xl grid-cols-2 divide-y divide-rose-400/20 px-5 py-3 sm:px-8 lg:grid-cols-4 lg:divide-x lg:divide-y-0">
          {STATS.map((item) => (
            <div key={item.label} data-reveal className="px-4 py-5 lg:px-7">
              <div className={`${styles.displayHeading} ${styles.landingHeadingText} flex items-baseline gap-1 text-3xl font-bold sm:text-4xl`}>
                <span data-counter={item.target}>{item.target}</span>
              </div>
              <p className="mt-1 text-sm font-semibold text-accent-text">{item.label}</p>
              <p className={`${styles.landingMutedText} mt-0.5 text-xs`}>{item.detail}</p>
            </div>
          ))}
        </div>
      </section>

      <div className={styles.sectionDivider} aria-hidden="true" />

      {/* Capabilities Grid */}
      <section id="features" className="relative z-10 mx-auto max-w-6xl px-5 py-14 sm:px-8">
        <SectionHeader
          index="01"
          eyebrow="Capabilities"
          title="Built so nothing slips to press."
        />

        <div className="mt-9 grid grid-cols-1 gap-5 sm:grid-cols-2">
          {FEATURES.map((feat) => {
            const Icon = feat.icon;
            return (
              <article
                key={feat.title}
                data-reveal
                className={`${styles.glassCard} rounded-2xl p-6`}
              >
                <div className="flex items-center justify-between gap-3">
                  <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-rose-500/35 bg-rose-600/15 text-accent-text">
                    <Icon className="h-5 w-5" />
                  </span>
                  <span className={`${styles.monoText} ${styles.landingPill} rounded-full px-2.5 py-0.5 text-[11px] font-medium`}>
                    {feat.badge}
                  </span>
                </div>
                <h3 className={`${styles.displayHeading} ${styles.landingHeadingText} mt-4 text-base font-semibold`}>
                  {feat.title}
                </h3>
                <p className={`${styles.landingBodyText} mt-1.5 text-sm leading-relaxed`}>
                  {feat.description}
                </p>
              </article>
            );
          })}
        </div>
      </section>

      <div className={styles.sectionDivider} aria-hidden="true" />

      {/* Workflow Steps */}
      <section id="how-it-works" className={`${styles.bandSurface} relative z-10 py-14`}>
        <div className="mx-auto max-w-6xl px-5 sm:px-8">
          <SectionHeader
            index="02"
            eyebrow="Workflow"
            title="Raw email to locked brief in four steps."
          />

          <div className="mt-9 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {STEPS.map((s) => (
              <div key={s.step} data-reveal className={`${styles.glassCard} rounded-2xl p-5`}>
                <span className={`${styles.monoText} ${styles.landingPill} inline-flex items-center rounded-full px-2.5 py-1 text-xs font-semibold`}>
                  {s.step}
                </span>
                <h3 className={`${styles.displayHeading} ${styles.landingHeadingText} mt-3.5 text-base font-semibold`}>
                  {s.title}
                </h3>
                <p className={`${styles.landingBodyText} mt-1.5 text-sm leading-relaxed`}>
                  {s.detail}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <div className={styles.sectionDivider} aria-hidden="true" />

      {/* Sample Preview + Bottom CTA */}
      <section id="preview" className="relative z-10 mx-auto max-w-6xl px-5 py-14 sm:px-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <SectionHeader
            index="03"
            eyebrow="Sample · Dancing Fish 480g → 600g"
            title="Verified actions + Do-Not-Change guardrails."
          />
        </div>

        <div data-reveal className={`${styles.glassCard} mt-8 overflow-hidden rounded-2xl`}>
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rose-400/20 px-6 py-3 text-xs">
            <span className={`${styles.monoText} ${styles.landingMutedText}`}>
              POST /sessions/sample → GET /analyze (SSE)
            </span>
            <span className="inline-flex items-center gap-1.5 font-medium text-accent-text">
              <span className="h-2 w-2 rounded-full bg-rose-500" />
              Verified against extracted PDF
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className={`${styles.landingMutedText} border-b border-rose-400/20 text-[11px] uppercase tracking-wider`}>
                  <th className="px-6 py-3 font-medium">Element</th>
                  <th className="px-6 py-3 font-medium">Current</th>
                  <th className="px-6 py-3 font-medium">New Value</th>
                  <th className="px-6 py-3 font-medium">Location</th>
                  <th className="px-6 py-3 font-medium">Origin</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-rose-400/15">
                {PREVIEW_ROWS.map((row) => (
                  <tr key={row.element} className="transition hover:bg-rose-500/10">
                    <td className={`${styles.landingHeadingText} px-6 py-3 font-medium`}>
                      {row.element}
                    </td>
                    <td className={`${styles.monoText} ${styles.landingMutedText} px-6 py-3`}>
                      {row.current}
                    </td>
                    <td className={`${styles.monoText} text-accent-text px-6 py-3 font-medium`}>
                      {row.next}
                    </td>
                    <td className={`${styles.landingBodyText} px-6 py-3`}>{row.location}</td>
                    <td className="px-6 py-3">
                      <span className={`${styles.landingPill} inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-medium`}>
                        {row.origin}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div
          data-reveal
          className={`${styles.glassCard} mt-10 flex flex-col items-start justify-between gap-6 rounded-3xl p-7 sm:flex-row sm:items-center sm:p-9`}
        >
          <div className="max-w-xl space-y-1.5">
            <h2 className={`${styles.displayHeading} ${styles.landingHeadingText} text-2xl font-bold sm:text-3xl`}>
              Ready to launch the workspace?
            </h2>
            <p className={`${styles.landingBodyText} text-sm`}>
              Sign in with Google to open the BriefForge Dashboard and run a carton change brief.
            </p>
          </div>
          <GoogleSignInButton variant="hero" />
        </div>
      </section>

      {/* Footer */}
      <footer className={`${styles.footerBar} relative z-10`}>
        <div className={`${styles.landingMutedText} mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 py-6 text-xs font-medium sm:px-8`}>
          <span>BriefForge · Artwork Change-Request Copilot</span>
          <span>Made with love by Team Tanthetha45</span>
        </div>
      </footer>
    </div>
  );
}
