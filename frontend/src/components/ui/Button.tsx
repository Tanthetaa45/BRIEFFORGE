/*
 * WHAT THIS FILE IS FOR
 *   Button primitive with variants (primary, secondary, ghost, danger), sizes and loading state.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Shared UI primitive used across the components.
 *
 * ON THE FRONTEND
 *   Every button in the app.
 */
import { Loader2 } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
type ButtonSize = "sm" | "md" | "lg";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  icon?: ReactNode;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    "bg-accent text-accent-fg border border-accent hover:bg-accent-hover hover:border-accent-hover focus-visible:ring-ring-focus disabled:bg-surface-disabled disabled:border-line disabled:text-ink-subtle",
  secondary:
    "bg-surface text-ink border border-line-strong hover:bg-surface-hover focus-visible:ring-ring-focus disabled:bg-surface-disabled disabled:text-ink-subtle",
  ghost:
    "bg-transparent text-ink-secondary border border-transparent hover:bg-surface-hover hover:text-ink focus-visible:ring-ring-focus disabled:text-ink-subtle",
  danger:
    "bg-surface text-error-text border border-error-border hover:bg-error-bg focus-visible:ring-ring-focus disabled:opacity-50",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "h-8 px-3 text-xs gap-1.5",
  md: "h-10 px-4 text-sm gap-2",
  lg: "h-11 px-5 text-sm gap-2",
};

export function Button({
  variant = "primary",
  size = "md",
  loading = false,
  icon,
  disabled,
  className = "",
  children,
  type = "button",
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`inline-flex items-center justify-center rounded-lg font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 cursor-pointer disabled:cursor-not-allowed ${VARIANT_CLASSES[variant]} ${SIZE_CLASSES[size]} ${className}`}
      {...rest}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin shrink-0" /> : icon}
      <span>{children}</span>
    </button>
  );
}
