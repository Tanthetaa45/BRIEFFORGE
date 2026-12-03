/*
 * WHAT THIS FILE IS FOR
 *   Form to add a brief row the agent missed (element, current, new, location, reason).
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Used by BriefReviewWorkspace; validated by lib/review-summary.ts, sent with addSessionManualRow (lib/api.ts).
 *
 * ON THE FRONTEND
 *   The 'Add row' dialog in the review screen.
 */
"use client";

import { Plus, X } from "lucide-react";
import { useMemo, useState } from "react";
import type { FormEvent } from "react";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { validateManualRowInput } from "@/lib/review-summary";
import type { ApiError } from "@/lib/api";
import type { ArtworkElement, BriefRow, ManualRowRequest } from "@/lib/types";

const THEME_OPTIONS = [
  { value: "weight", label: "Weight" },
  { value: "recipe", label: "Recipe" },
  { value: "copy", label: "Copy" },
  { value: "barcode", label: "Barcode" },
  { value: "other", label: "Other" },
] as const;

interface ManualRowFormProps {
  elements: ArtworkElement[];
  submitting: boolean;
  apiError: ApiError | null;
  onSubmit: (input: ManualRowRequest) => Promise<BriefRow | null>;
  onCancel: () => void;
}

export function ManualRowForm({
  elements,
  submitting,
  apiError,
  onSubmit,
  onCancel,
}: ManualRowFormProps) {
  const [element, setElement] = useState("");
  const [theme, setTheme] = useState("other");
  const [currentValue, setCurrentValue] = useState("");
  const [newValue, setNewValue] = useState("");
  const [location, setLocation] = useState("");
  const [reason, setReason] = useState("");
  const [selectedElementIds, setSelectedElementIds] = useState<string[]>([]);
  const [elementSearch, setElementSearch] = useState("");
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<"element" | "current_value" | "new_value" | "location" | "reason", string>>
  >({});

  const selectableElements = useMemo(() => {
    const q = elementSearch.trim().toLowerCase();
    return elements.filter((el) => {
      if (el.kind === "dieline") return false;
      if (!q) return true;
      return (
        el.id.toLowerCase().includes(q) ||
        el.text.toLowerCase().includes(q) ||
        el.panel.toLowerCase().includes(q)
      );
    });
  }, [elements, elementSearch]);

  const handleToggleElementId = (el: ArtworkElement) => {
    setSelectedElementIds((prev) => {
      const exists = prev.includes(el.id);
      const next = exists ? prev.filter((id) => id !== el.id) : [...prev, el.id];
      if (!exists) {
        // Helpful prefill only when the user hasn't typed values yet.
        if (!currentValue.trim() && el.text.trim()) {
          setCurrentValue(el.text.trim());
        }
        if (!location.trim()) {
          setLocation(`${el.panel.replaceAll("_", " ")} panel, page ${el.page}`);
        }
      }
      return next;
    });
  };

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (submitting) return;

    const validation = validateManualRowInput({
      element,
      current_value: currentValue,
      new_value: newValue,
      location,
      reason,
      theme,
      element_ids: selectedElementIds,
    });

    if (!validation.valid || !validation.payload) {
      setFieldErrors(validation.errors);
      return;
    }

    setFieldErrors({});
    const created = await onSubmit(validation.payload);
    if (created) {
      onCancel();
    }
  };

  return (
    <form
      onSubmit={(e) => void handleSubmit(e)}
      noValidate
      className="space-y-4 rounded-xl border border-accent-border bg-surface-secondary p-5"
      aria-label="Add manual brief row"
    >
      <div className="flex items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-ink">Add Manual Brief Row</h3>
          <p className="text-xs text-ink-muted">
            Supplement the brief with a reviewer-written change. Manual rows are saved as accepted
            and can be edited, rejected, or deferred afterward.
          </p>
        </div>
        <button
          type="button"
          onClick={onCancel}
          disabled={submitting}
          aria-label="Close manual row form"
          className="rounded-md p-1 text-ink-muted hover:bg-surface-hover hover:text-ink cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {apiError ? (
        <Alert tone="error" title="Could not add manual row">
          {apiError.message}
        </Alert>
      ) : null}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="space-y-1 sm:col-span-2">
          <label htmlFor="manual-row-element" className="text-xs font-medium text-ink">
            Element / Change Description <span className="text-error-icon">*</span>
          </label>
          <input
            id="manual-row-element"
            type="text"
            value={element}
            disabled={submitting}
            onChange={(e) => {
              setElement(e.target.value);
              setFieldErrors((prev) => ({ ...prev, element: undefined }));
            }}
            placeholder="e.g. Recycling symbol on back panel"
            className="w-full rounded-lg border border-line-strong bg-surface-input px-3 py-2 text-xs text-ink placeholder:text-ink-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus disabled:bg-surface-disabled"
          />
          {fieldErrors.element ? (
            <p role="alert" className="text-[11px] font-medium text-error-text">
              {fieldErrors.element}
            </p>
          ) : null}
        </div>

        <div className="space-y-1">
          <label htmlFor="manual-row-theme" className="text-xs font-medium text-ink">
            Category / Theme
          </label>
          <select
            id="manual-row-theme"
            value={theme}
            disabled={submitting}
            onChange={(e) => setTheme(e.target.value)}
            className="w-full rounded-lg border border-line-strong bg-surface-input px-3 py-2 text-xs text-ink focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus disabled:bg-surface-disabled"
          >
            {THEME_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div className="space-y-1">
          <label htmlFor="manual-row-current" className="text-xs font-medium text-ink">
            Current Value on Artwork <span className="text-error-icon">*</span>
          </label>
          <textarea
            id="manual-row-current"
            rows={2}
            value={currentValue}
            disabled={submitting}
            onChange={(e) => {
              setCurrentValue(e.target.value);
              setFieldErrors((prev) => ({ ...prev, current_value: undefined }));
            }}
            placeholder="Exact current copy or '(none on pack)'"
            className="w-full rounded-lg border border-line-strong bg-surface-input px-3 py-2 font-mono text-xs text-ink placeholder:text-ink-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus disabled:bg-surface-disabled"
          />
          {fieldErrors.current_value ? (
            <p role="alert" className="text-[11px] font-medium text-error-text">
              {fieldErrors.current_value}
            </p>
          ) : null}
        </div>

        <div className="space-y-1">
          <label htmlFor="manual-row-new" className="text-xs font-medium text-ink">
            Proposed New Value <span className="text-error-icon">*</span>
          </label>
          <textarea
            id="manual-row-new"
            rows={2}
            value={newValue}
            disabled={submitting}
            onChange={(e) => {
              setNewValue(e.target.value);
              setFieldErrors((prev) => ({ ...prev, new_value: undefined }));
            }}
            placeholder="Exact replacement copy, REMOVE, or LEAVE EMPTY"
            className="w-full rounded-lg border border-line-strong bg-surface-input px-3 py-2 font-mono text-xs text-ink placeholder:text-ink-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus disabled:bg-surface-disabled"
          />
          {fieldErrors.new_value ? (
            <p role="alert" className="text-[11px] font-medium text-error-text">
              {fieldErrors.new_value}
            </p>
          ) : null}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div className="space-y-1">
          <label htmlFor="manual-row-location" className="text-xs font-medium text-ink">
            Artwork Location <span className="text-error-icon">*</span>
          </label>
          <input
            id="manual-row-location"
            type="text"
            value={location}
            disabled={submitting}
            onChange={(e) => {
              setLocation(e.target.value);
              setFieldErrors((prev) => ({ ...prev, location: undefined }));
            }}
            placeholder="e.g. Back panel, page 1"
            className="w-full rounded-lg border border-line-strong bg-surface-input px-3 py-2 text-xs text-ink placeholder:text-ink-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus disabled:bg-surface-disabled"
          />
          {fieldErrors.location ? (
            <p role="alert" className="text-[11px] font-medium text-error-text">
              {fieldErrors.location}
            </p>
          ) : null}
        </div>

        <div className="space-y-1">
          <label htmlFor="manual-row-reason" className="text-xs font-medium text-ink">
            Reason / Justification <span className="text-error-icon">*</span>
          </label>
          <input
            id="manual-row-reason"
            type="text"
            value={reason}
            disabled={submitting}
            onChange={(e) => {
              setReason(e.target.value);
              setFieldErrors((prev) => ({ ...prev, reason: undefined }));
            }}
            placeholder="Why this change is needed"
            className="w-full rounded-lg border border-line-strong bg-surface-input px-3 py-2 text-xs text-ink placeholder:text-ink-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus disabled:bg-surface-disabled"
          />
          {fieldErrors.reason ? (
            <p role="alert" className="text-[11px] font-medium text-error-text">
              {fieldErrors.reason}
            </p>
          ) : null}
        </div>
      </div>

      {/* Optional Extracted Element Linker */}
      {elements.length > 0 ? (
        <div className="space-y-2 rounded-lg border border-line bg-surface p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label htmlFor="manual-row-el-search" className="text-xs font-medium text-ink">
              Link Extracted Artwork Elements (Optional)
            </label>
            <span className="font-mono text-[11px] text-ink-muted">
              {selectedElementIds.length} selected
            </span>
          </div>
          <input
            id="manual-row-el-search"
            type="search"
            value={elementSearch}
            disabled={submitting}
            onChange={(e) => setElementSearch(e.target.value)}
            placeholder="Filter elements by ID, text, or panel…"
            className="w-full rounded-md border border-line bg-surface-input px-2.5 py-1.5 text-xs text-ink placeholder:text-ink-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus"
          />
          <div className="max-h-36 space-y-1 overflow-y-auto pr-1">
            {selectableElements.slice(0, 40).map((el) => {
              const checked = selectedElementIds.includes(el.id);
              return (
                <label
                  key={el.id}
                  className={`flex items-center gap-2 rounded px-2 py-1 text-xs cursor-pointer ${
                    checked ? "bg-accent-soft text-accent-text" : "hover:bg-surface-hover text-ink-secondary"
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={submitting}
                    onChange={() => handleToggleElementId(el)}
                    className="h-3.5 w-3.5 rounded border-line-strong accent-accent"
                  />
                  <span className="font-mono text-[11px] font-semibold">{el.id}</span>
                  <span className="truncate flex-1">{el.text.trim() || `[${el.kind}]`}</span>
                  <span className="shrink-0 font-mono text-[10px] text-ink-subtle">
                    p.{el.page} · {el.panel}
                  </span>
                </label>
              );
            })}
          </div>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
        <Button variant="secondary" size="sm" disabled={submitting} onClick={onCancel}>
          Cancel
        </Button>
        <Button
          type="submit"
          variant="primary"
          size="sm"
          loading={submitting}
          icon={<Plus className="h-3.5 w-3.5" />}
        >
          {submitting ? "Adding Row…" : "Add Manual Row"}
        </Button>
      </div>
    </form>
  );
}
