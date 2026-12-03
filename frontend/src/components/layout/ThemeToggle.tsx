/*
 * WHAT THIS FILE IS FOR
 *   Light / dark / system theme switch.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Used by AppShell; reads and sets the preference through lib/theme-context.tsx (stored in localStorage).
 *
 * ON THE FRONTEND
 *   The theme buttons in the header.
 */
"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import type { ComponentType } from "react";
import { useTheme } from "@/lib/theme-context";
import type { ThemePreference } from "@/lib/theme-context";

interface ThemeOption {
  value: ThemePreference;
  label: string;
  ariaLabel: string;
  Icon: ComponentType<{ className?: string }>;
}

const THEME_OPTIONS: ThemeOption[] = [
  { value: "light", label: "Light", ariaLabel: "Use light theme", Icon: Sun },
  { value: "dark", label: "Dark", ariaLabel: "Use dark theme", Icon: Moon },
  { value: "system", label: "System", ariaLabel: "Use system theme", Icon: Monitor },
];

interface ThemeToggleProps {
  /** "full" shows icons + labels (desktop sidebar); "compact" shows icons only (mobile header). */
  variant?: "full" | "compact";
  className?: string;
}

export function ThemeToggle({ variant = "full", className = "" }: ThemeToggleProps) {
  const { preference, setPreference } = useTheme();
  const isCompact = variant === "compact";

  return (
    <div
      role="group"
      aria-label="Color theme"
      className={`inline-grid grid-cols-3 items-center rounded-lg border border-line bg-surface-secondary p-0.5 ${
        isCompact ? "h-8 w-[104px]" : "h-8 w-full"
      } ${className}`}
    >
      {THEME_OPTIONS.map(({ value, label, ariaLabel, Icon }) => {
        const isActive = preference === value;
        return (
          <button
            key={value}
            type="button"
            onClick={() => setPreference(value)}
            aria-label={ariaLabel}
            aria-pressed={isActive}
            title={ariaLabel}
            className={`inline-flex h-full items-center justify-center gap-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus ${
              isActive
                ? "bg-surface-elevated text-ink shadow-xs"
                : "text-ink-muted hover:text-ink"
            }`}
          >
            <Icon className="h-3.5 w-3.5 shrink-0" />
            {!isCompact ? <span className="truncate text-[11px]">{label}</span> : null}
          </button>
        );
      })}
    </div>
  );
}
