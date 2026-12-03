/*
 * WHAT THIS FILE IS FOR
 *   Download buttons for the finalised brief: PDF, XLSX, CSV and the annotated artwork PNG.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Used by BriefReviewWorkspace once the session is final; downloads via downloadSessionExport (lib/api.ts) ->
 *   GET /sessions/{id}/export?fmt=<format>.
 *
 * ON THE FRONTEND
 *   The export card that appears after finalising.
 */
"use client";

import {
  CheckCircle2,
  Download,
  FileSpreadsheet,
  FileText,
  Image as ImageIcon,
  Lock,
  Table2,
} from "lucide-react";
import { useRef, useState } from "react";
import type { ComponentType } from "react";
import { Alert } from "@/components/ui/Alert";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { ApiError, downloadSessionExport } from "@/lib/api";
import type { ExportFormat } from "@/lib/types";

interface ExportOption {
  fmt: ExportFormat;
  title: string;
  formatLabel: string;
  description: string;
  Icon: ComponentType<{ className?: string }>;
}

const EXPORT_OPTIONS: ExportOption[] = [
  {
    fmt: "pdf",
    title: "Revision Brief PDF",
    formatLabel: "PDF",
    description:
      "Designer-ready brief with change table, status counts, Do-Not-Change list, and annotated preview.",
    Icon: FileText,
  },
  {
    fmt: "xlsx",
    title: "Production Workbook",
    formatLabel: "XLSX",
    description:
      "Formatted Excel workbook with Change Brief and Do Not Change sheets, filters, and status styling.",
    Icon: FileSpreadsheet,
  },
  {
    fmt: "csv",
    title: "Structured Change Data",
    formatLabel: "CSV",
    description:
      "UTF-8 machine-readable CSV with finalized change rows, element IDs, and Do-Not-Change section.",
    Icon: Table2,
  },
  {
    fmt: "png",
    title: "Annotated Artwork",
    formatLabel: "PNG / ZIP",
    description:
      "Rendered artwork markup with color-coded row callouts and legend (ZIP archive for multi-page PDFs).",
    Icon: ImageIcon,
  },
];

interface ExportDeliverablesProps {
  sessionId: string;
  finalVersion: number;
  finalizedAt: string | null;
}

export function ExportDeliverables({
  sessionId,
  finalVersion,
  finalizedAt,
}: ExportDeliverablesProps) {
  const [loadingByFmt, setLoadingByFmt] = useState<Partial<Record<ExportFormat, boolean>>>({});
  const [errorByFmt, setErrorByFmt] = useState<Partial<Record<ExportFormat, string>>>({});
  const [downloadedByFmt, setDownloadedByFmt] = useState<Partial<Record<ExportFormat, string>>>({});
  const inFlightRef = useRef<Set<ExportFormat>>(new Set());

  const handleDownload = async (fmt: ExportFormat) => {
    if (inFlightRef.current.has(fmt)) return;

    inFlightRef.current.add(fmt);
    setLoadingByFmt((prev) => ({ ...prev, [fmt]: true }));
    setErrorByFmt((prev) => {
      if (!(fmt in prev)) return prev;
      const next = { ...prev };
      delete next[fmt];
      return next;
    });

    try {
      const { filename } = await downloadSessionExport(sessionId, fmt);
      setDownloadedByFmt((prev) => ({ ...prev, [fmt]: filename }));
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : `Unable to download ${fmt.toUpperCase()} export.`;
      setErrorByFmt((prev) => ({ ...prev, [fmt]: msg }));
    } finally {
      inFlightRef.current.delete(fmt);
      setLoadingByFmt((prev) => ({ ...prev, [fmt]: false }));
    }
  };

  return (
    <Card>
      <CardHeader
        title="Export Finalized Deliverables"
        description="All downloads are generated directly from the immutable finalized brief snapshot."
        badge={
          <Badge tone="success">
            <Lock className="h-3 w-3" />
            Final v{finalVersion}
            {finalizedAt ? ` · ${finalizedAt}` : ""}
          </Badge>
        }
      />

      <div className="grid grid-cols-1 gap-4 p-6 md:grid-cols-2">
        {EXPORT_OPTIONS.map(({ fmt, title, formatLabel, description, Icon }) => {
          const isLoading = Boolean(loadingByFmt[fmt]);
          const errorMsg = errorByFmt[fmt] ?? null;
          const downloadedName = downloadedByFmt[fmt] ?? null;

          return (
            <div
              key={fmt}
              className="flex flex-col justify-between gap-3 rounded-xl border border-line bg-surface-secondary p-4"
            >
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-line bg-surface text-accent-text">
                      <Icon className="h-4 w-4" />
                    </span>
                    <h3 className="text-xs font-semibold text-ink">{title}</h3>
                  </div>
                  <Badge tone="neutral">{formatLabel}</Badge>
                </div>
                <p className="text-xs leading-relaxed text-ink-muted">{description}</p>
              </div>

              <div className="space-y-2">
                {errorMsg ? (
                  <Alert tone="error" title={`${formatLabel} export failed`}>
                    {errorMsg}
                  </Alert>
                ) : null}

                {downloadedName && !errorMsg ? (
                  <p className="flex items-center gap-1.5 truncate text-[11px] font-medium text-success-text">
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-success-icon" />
                    <span className="truncate">Downloaded {downloadedName}</span>
                  </p>
                ) : null}

                <Button
                  variant="secondary"
                  size="sm"
                  className="w-full"
                  loading={isLoading}
                  disabled={isLoading}
                  icon={<Download className="h-3.5 w-3.5" />}
                  onClick={() => void handleDownload(fmt)}
                >
                  {isLoading ? `Generating ${formatLabel}…` : `Download ${formatLabel}`}
                </Button>
              </div>
            </div>
          );
        })}
      </div>
    </Card>
  );
}
