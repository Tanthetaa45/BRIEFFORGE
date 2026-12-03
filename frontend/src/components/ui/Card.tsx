/*
 * WHAT THIS FILE IS FOR
 *   Card container and card header (title, description, badge, action).
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Shared UI primitive used across the components.
 *
 * ON THE FRONTEND
 *   The panels the app is laid out in.
 */
import type { ReactNode } from "react";

interface CardProps {
  children: ReactNode;
  className?: string;
}

export function Card({ children, className = "" }: CardProps) {
  return (
    <section
      className={`rounded-xl border border-line bg-surface shadow-[var(--shadow-card)] ${className}`}
    >
      {children}
    </section>
  );
}

interface CardHeaderProps {
  title: string;
  description?: string;
  badge?: ReactNode;
  action?: ReactNode;
}

export function CardHeader({ title, description, badge, action }: CardHeaderProps) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line-muted px-6 py-4">
      <div className="min-w-0 space-y-1">
        <div className="flex items-center gap-2.5">
          <h2 className="text-sm font-semibold tracking-tight text-ink">{title}</h2>
          {badge}
        </div>
        {description ? (
          <p className="text-xs leading-relaxed text-ink-muted">{description}</p>
        ) : null}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}
