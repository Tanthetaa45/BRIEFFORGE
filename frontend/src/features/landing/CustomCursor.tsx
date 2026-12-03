/*
 * WHAT THIS FILE IS FOR
 *   Lightweight desktop cursor glow scoped strictly to the LandingPage wrapper.
 *   Automatically disabled on touch devices and when prefers-reduced-motion is enabled.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Rendered inside LandingPage only; styled by landing.module.css.
 *
 * ON THE FRONTEND
 *   The soft glow that follows the mouse on the landing page (desktop only).
 */
"use client";

import { useEffect, useRef, useState } from "react";
import styles from "./landing.module.css";

export function CustomCursor() {
  const ref = useRef<HTMLDivElement>(null);
  const [enabled, setEnabled] = useState(false);

  useEffect(() => {
    const finePointer = window.matchMedia("(pointer: fine)").matches;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!finePointer || reduced) return;

    const timer = window.setTimeout(() => setEnabled(true), 0);

    let targetX = -100;
    let targetY = -100;
    let currentX = -100;
    let currentY = -100;
    let rafId = 0;

    const onMove = (e: PointerEvent) => {
      targetX = e.clientX;
      targetY = e.clientY;
    };

    const tick = () => {
      currentX += (targetX - currentX) * 0.18;
      currentY += (targetY - currentY) * 0.18;
      if (ref.current) {
        ref.current.style.transform = `translate3d(${currentX}px, ${currentY}px, 0)`;
      }
      rafId = window.requestAnimationFrame(tick);
    };

    window.addEventListener("pointermove", onMove, { passive: true });
    rafId = window.requestAnimationFrame(tick);

    return () => {
      window.clearTimeout(timer);
      window.cancelAnimationFrame(rafId);
      window.removeEventListener("pointermove", onMove);
    };
  }, []);

  if (!enabled) return null;
  return <div ref={ref} aria-hidden="true" className={styles.cursorGlow} />;
}
