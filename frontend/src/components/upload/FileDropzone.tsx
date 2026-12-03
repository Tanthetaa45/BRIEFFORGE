/*
 * WHAT THIS FILE IS FOR
 *   Drag-and-drop / click-to-pick file input with type and size checks.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Used by UploadWorkspace for the artwork PDF and the optional content-sheet XLSX.
 *
 * ON THE FRONTEND
 *   The two drop areas on the upload screen.
 */
"use client";

import { FileSpreadsheet, FileText, RefreshCw, Trash2, UploadCloud } from "lucide-react";
import { useId, useRef, useState } from "react";
import type { ChangeEvent, DragEvent } from "react";

interface FileDropzoneProps {
  label: string;
  helperText: string;
  accept: string;
  allowedExtensions: string[];
  file: File | null;
  required?: boolean;
  disabled?: boolean;
  iconKind?: "pdf" | "xlsx";
  onFileSelect: (file: File | null) => void;
  onValidationError?: (message: string | null) => void;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function FileDropzone({
  label,
  helperText,
  accept,
  allowedExtensions,
  file,
  required = false,
  disabled = false,
  iconKind = "pdf",
  onFileSelect,
  onValidationError,
}: FileDropzoneProps) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const validateAndApply = (candidate: File | null) => {
    if (!candidate) {
      setLocalError(null);
      onValidationError?.(null);
      onFileSelect(null);
      return;
    }

    const lowerName = candidate.name.toLowerCase();
    const hasAllowedExt = allowedExtensions.some((ext) => lowerName.endsWith(ext));
    if (!hasAllowedExt) {
      const msg = `Unsupported file "${candidate.name}". Please select a ${allowedExtensions.join(" or ")} file.`;
      setLocalError(msg);
      onValidationError?.(msg);
      return;
    }

    if (candidate.size === 0) {
      const msg = `Selected file "${candidate.name}" is empty.`;
      setLocalError(msg);
      onValidationError?.(msg);
      return;
    }

    setLocalError(null);
    onValidationError?.(null);
    onFileSelect(candidate);
  };

  const handleInputChange = (e: ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0] ?? null;
    validateAndApply(selected);
    // Reset input value so re-selecting the same filename triggers onChange.
    e.target.value = "";
  };

  const handleDragOver = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    if (!disabled) setDragging(true);
  };

  const handleDragLeave = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    if (disabled) return;
    const dropped = e.dataTransfer.files?.[0] ?? null;
    validateAndApply(dropped);
  };

  const openPicker = () => {
    if (!disabled) {
      inputRef.current?.click();
    }
  };

  const FileIcon = iconKind === "xlsx" ? FileSpreadsheet : FileText;

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor={inputId} className="text-xs font-semibold text-ink">
          {label}
          {required ? (
            <span className="ml-1 text-error-icon" aria-hidden="true">
              *
            </span>
          ) : (
            <span className="ml-1.5 font-normal text-ink-subtle">(Optional)</span>
          )}
        </label>
        <span className="font-mono text-[11px] uppercase text-ink-subtle">
          {allowedExtensions.join(" / ")}
        </span>
      </div>

      <input
        id={inputId}
        ref={inputRef}
        type="file"
        accept={accept}
        disabled={disabled}
        onChange={handleInputChange}
        className="sr-only"
      />

      {file ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-surface-secondary px-4 py-3">
          <div className="flex items-center gap-3 min-w-0">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-line bg-surface text-accent-text">
              <FileIcon className="h-4 w-4" />
            </span>
            <div className="min-w-0">
              <p className="truncate text-sm font-medium text-ink">{file.name}</p>
              <p className="font-mono text-[11px] text-ink-muted">{formatBytes(file.size)}</p>
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              disabled={disabled}
              onClick={openPicker}
              className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface px-2.5 py-1.5 text-xs font-medium text-ink-secondary hover:bg-surface-hover hover:text-ink disabled:opacity-50 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Replace
            </button>
            <button
              type="button"
              disabled={disabled}
              onClick={() => validateAndApply(null)}
              aria-label={`Remove ${label}`}
              className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2.5 py-1.5 text-xs font-medium text-error-text hover:border-error-border hover:bg-error-bg disabled:opacity-50 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Remove
            </button>
          </div>
        </div>
      ) : (
        <div
          role="button"
          tabIndex={disabled ? -1 : 0}
          onClick={openPicker}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              openPicker();
            }
          }}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
          className={`flex flex-col items-center justify-center rounded-lg border border-dashed px-4 py-6 text-center transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring-focus ${
            disabled
              ? "cursor-not-allowed border-line bg-surface-disabled opacity-60"
              : dragging
                ? "cursor-pointer border-accent bg-accent-soft"
                : "cursor-pointer border-line-strong bg-surface-secondary hover:border-ink-muted hover:bg-surface-hover"
          }`}
        >
          <span className="mb-2 flex h-9 w-9 items-center justify-center rounded-full border border-line bg-surface text-ink-secondary">
            <UploadCloud className="h-4 w-4" />
          </span>
          <p className="text-sm font-medium text-ink">
            Drop file here, or{" "}
            <span className="text-accent-text underline underline-offset-2">browse</span>
          </p>
          <p className="mt-1 text-xs text-ink-muted">{helperText}</p>
        </div>
      )}

      {localError ? (
        <p role="alert" className="text-xs font-medium text-error-text">
          {localError}
        </p>
      ) : null}
    </div>
  );
}
