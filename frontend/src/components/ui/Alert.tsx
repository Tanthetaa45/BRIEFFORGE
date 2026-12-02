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
    box: "border-red-200 bg-red-50/90 text-red-900",
    icon: <AlertCircle className="h-4 w-4 text-red-600 shrink-0 mt-0.5" />,
  },
  warning: {
    box: "border-amber-200 bg-amber-50/90 text-amber-900",
    icon: <TriangleAlert className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />,
  },
  info: {
    box: "border-blue-200 bg-blue-50/80 text-slate-800",
    icon: <Info className="h-4 w-4 text-[#1d4ed8] shrink-0 mt-0.5" />,
  },
  success: {
    box: "border-emerald-200 bg-emerald-50/90 text-emerald-900",
    icon: <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />,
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
