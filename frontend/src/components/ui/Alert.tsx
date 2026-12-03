/*
 * WHAT THIS FILE IS FOR
 *   Small alert box (info / success / warning / danger) with optional title and action.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Shared UI primitive used across analysis, artwork, review and upload components.
 *
 * ON THE FRONTEND
 *   Every coloured message box in the app.
 */
import { AlertCircle, CheckCircle2, Info, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

type AlertTone = "error" | "warning" | "info" | "success";

interface AlertProps {
  tone: AlertTone;
  title?: string;
  children: ReactNode;
  action?: ReactNode;
}

const STYLES: Record<AlertTone, { box: string; icon: ReactNode }> = {
  error: {
    box: "border-error-border bg-error-bg text-error-text",
    icon: <AlertCircle className="h-4 w-4 text-error-icon shrink-0 mt-0.5" />,
  },
  warning: {
    box: "border-warning-border bg-warning-bg text-warning-text",
    icon: <TriangleAlert className="h-4 w-4 text-warning-icon shrink-0 mt-0.5" />,
  },
  info: {
    box: "border-info-border bg-info-bg text-info-text",
    icon: <Info className="h-4 w-4 text-info-icon shrink-0 mt-0.5" />,
  },
  success: {
    box: "border-success-border bg-success-bg text-success-text",
    icon: <CheckCircle2 className="h-4 w-4 text-success-icon shrink-0 mt-0.5" />,
  },
};

export function Alert({ tone, title, children, action }: AlertProps) {
  const { box, icon } = STYLES[tone];
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={`flex items-start justify-between gap-3 rounded-lg border px-4 py-3 text-sm ${box}`}
    >
      <div className="flex items-start gap-2.5 min-w-0">
        {icon}
        <div className="space-y-0.5 min-w-0">
          {title ? <p className="font-semibold leading-snug">{title}</p> : null}
          <div className="text-xs leading-relaxed opacity-95">{children}</div>
        </div>
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}
