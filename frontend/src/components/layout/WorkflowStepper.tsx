/*
 * WHAT THIS FILE IS FOR
 *   The list of workflow steps and the stepper that highlights the current one.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Used by AppShell with the active step chosen by each page.
 *
 * ON THE FRONTEND
 *   The step indicator across the top of the app.
 */
import { Check } from "lucide-react";
import type { WorkflowStepId } from "@/lib/types";

export interface WorkflowStepDef {
  id: WorkflowStepId;
  number: number;
  label: string;
  caption: string;
}

export const WORKFLOW_STEPS: WorkflowStepDef[] = [
  { id: "upload", number: 1, label: "Upload", caption: "Artwork & request" },
  { id: "analyze", number: 2, label: "Analyze & Check", caption: "Changes, conflicts & Q&A" },
  { id: "review", number: 3, label: "Review Brief", caption: "Approve row by row" },
  { id: "export", number: 4, label: "Export", caption: "Designer deliverables" },
];

interface WorkflowStepperProps {
  activeStep: WorkflowStepId;
}

export function WorkflowStepper({ activeStep }: WorkflowStepperProps) {
  const activeIndex = WORKFLOW_STEPS.findIndex((s) => s.id === activeStep);

  return (
    <nav aria-label="Revision workflow progress" className="w-full">
      <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4 sm:gap-3">
        {WORKFLOW_STEPS.map((step, index) => {
          const isCompleted = index < activeIndex;
          const isCurrent = index === activeIndex;

          return (
            <li
              key={step.id}
              aria-current={isCurrent ? "step" : undefined}
              className={`flex items-center gap-3 rounded-lg border px-3.5 py-2.5 transition-colors ${
                isCurrent
                  ? "border-accent-border bg-accent-soft"
                  : isCompleted
                    ? "border-line bg-surface"
                    : "border-line bg-surface-secondary"
              }`}
            >
              <span
                className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${
                  isCurrent
                    ? "bg-accent text-accent-fg"
                    : isCompleted
                      ? "bg-success-solid text-white"
                      : "border border-line-strong bg-surface text-ink-muted"
                }`}
              >
                {isCompleted ? <Check className="h-3.5 w-3.5" /> : step.number}
              </span>
              <div className="min-w-0">
                <p
                  className={`truncate text-xs font-semibold ${
                    isCurrent ? "text-accent-text" : isCompleted ? "text-ink" : "text-ink-muted"
                  }`}
                >
                  {step.label}
                </p>
                <p className="truncate text-[11px] text-ink-muted">{step.caption}</p>
              </div>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
