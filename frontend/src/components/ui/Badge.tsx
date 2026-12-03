/*
 * WHAT THIS FILE IS FOR
 *   Small coloured label (tone: neutral, accent, success, warning, danger).
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Shared UI primitive used across the components.
 *
 * ON THE FRONTEND
 *   Status chips such as row origin, stage status and confidence.
 */
import type { ReactNode } from "react";

type BadgeTone = "neutral" | "accent" | "success" | "warning" | "danger";

interface BadgeProps {
  tone?: BadgeTone;
  children: ReactNode;
  className?: string;
}

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: "bg-surface-secondary text-ink-secondary border-line",
  accent: "bg-accent-soft text-accent-text border-accent-border",
  success: "bg-success-bg text-success-text border-success-border",
  warning: "bg-warning-bg text-warning-text border-warning-border",
  danger: "bg-error-bg text-error-text border-error-border",
};

export function Badge({ tone = "neutral", children, className = "" }: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium tracking-wide ${TONE_CLASSES[tone]} ${className}`}
    >
      {children}
    </span>
  );
}
