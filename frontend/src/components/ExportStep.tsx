"use client";

import {
  BadgeCheck,
  Download,
  FileCode2,
  FileSpreadsheet,
  FileText,
  Image as ImageIcon,
  PlusCircle,
} from "lucide-react";
import { getExportUrl } from "@/lib/api";
import type { BriefRow, DoNotChange } from "@/lib/types";

interface ExportStepProps {
  sessionId: string;
  finalVersion: number;
  rows: BriefRow[];
  doNotChange: DoNotChange[];
  onStartNew: () => void;
}

export function ExportStep({
  sessionId,
  finalVersion,
  rows,
  doNotChange,
  onStartNew,
}: ExportStepProps) {
  const accepted = rows.filter((r) => r.status === "accepted").length;
  const edited = rows.filter((r) => r.status === "edited").length;
  const rejected = rows.filter((r) => r.status === "rejected").length;
  const manual = rows.filter((r) => r.origin === "manual").length;

  const downloads = [
    {
      fmt: "pdf" as const,
      title: "Designer Revision PDF",
      desc: "Six-column brief grouped by theme, Do-Not-Change locklist & annotated thumbnail.",
      icon: FileText,
      primary: true,
    },
    {
      fmt: "png" as const,
      title: "Annotated Artwork PNG",
      desc: "High-resolution dieline render with colour-coded numbered callouts.",
      icon: ImageIcon,
    },
    {
      fmt: "xlsx" as const,
      title: "Excel Tracker (XLSX)",
      desc: "Multi-sheet workbook: Revision Brief, Do Not Change & Conflicts.",
      icon: FileSpreadsheet,
    },
    {
      fmt: "csv" as const,
      title: "Structured CSV",
      desc: "UTF-8 tabular export ready for PLM, DAM, or workflow automation.",
      icon: FileCode2,
    },
  ];

  return (
    <div className="space-y-6 animate-panel-enter">
      {/* Finalized Hero Banner */}
      <div className="esko-hero rounded-2xl p-6 text-white shadow-lg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="space-y-2">
          <div className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/20 px-3 py-1 text-xs font-semibold text-emerald-200 ring-1 ring-emerald-400/40">
            <BadgeCheck className="h-4 w-4 text-emerald-300" aria-hidden="true" />
            Finalized &amp; Audit-Locked · v{finalVersion || 1}
          </div>
          <h2 className="text-xl font-bold tracking-tight heading-balance">
            Designer Revision Brief Ready for Studio Handoff
          </h2>
          <p className="text-xs text-slate-200">
            Session <span className="font-mono text-white">{sessionId}</span> is verified and ready
            for downstream pre-press execution.
          </p>
        </div>
        <button
          type="button"
          onClick={onStartNew}
          className="shrink-0 inline-flex items-center gap-2 rounded-xl bg-white px-4 py-2.5 text-sm font-semibold text-slate-900 shadow-sm hover:bg-sky-50 cursor-pointer"
        >
          <PlusCircle className="h-4 w-4 text-[#0072ce]" aria-hidden="true" />
          New Change Request
        </button>
      </div>

      {/* Metrics */}
      <div className="grid gap-3 sm:grid-cols-5">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <div className="text-xs font-medium text-slate-500">Total Brief Rows</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">{rows.length}</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <div className="text-xs font-medium text-slate-500">Accepted</div>
          <div className="mt-1 text-2xl font-bold text-emerald-700">{accepted}</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <div className="text-xs font-medium text-slate-500">Edited</div>
          <div className="mt-1 text-2xl font-bold text-[#0072ce]">{edited}</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <div className="text-xs font-medium text-slate-500">Rejected / Manual</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">
            {rejected} / {manual}
          </div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <div className="text-xs font-medium text-slate-500">Do-Not-Change Groups</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">{doNotChange.length}</div>
        </div>
      </div>

      {/* Download Cards + Annotated Artwork Preview */}
      <div className="grid gap-6 lg:grid-cols-12 items-start">
        <div className="lg:col-span-5 space-y-3">
          {downloads.map((d) => {
            const Icon = d.icon;
            return (
              <a
                key={d.fmt}
                href={getExportUrl(sessionId, d.fmt)}
                download
                className={`group block rounded-2xl border p-4 transition-all shadow-2xs ${
                  d.primary
                    ? "border-[#0072ce] bg-[#0072ce] text-white hover:bg-[#005aa3]"
                    : "border-slate-200 bg-white text-slate-900 hover:border-slate-300 hover:bg-slate-50"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <Icon
                      className={`h-5 w-5 ${d.primary ? "text-white" : "text-[#0072ce]"}`}
                      aria-hidden="true"
                    />
                    <span className="text-sm font-semibold">{d.title}</span>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-mono text-[11px] font-semibold uppercase ${
                      d.primary
                        ? "bg-white/20 text-white"
                        : "bg-slate-100 text-slate-700 group-hover:bg-slate-200"
                    }`}
                  >
                    <Download className="h-3 w-3" aria-hidden="true" />
                    .{d.fmt}
                  </span>
                </div>
                <p className={`mt-1.5 text-xs ${d.primary ? "text-sky-100" : "text-slate-600"}`}>
                  {d.desc}
                </p>
              </a>
            );
          })}
        </div>

        <div className="lg:col-span-7 rounded-2xl border border-slate-200 bg-white shadow-sm overflow-hidden">
          <div className="bg-[#0b132b] px-4 py-3 text-white flex items-center justify-between">
            <span className="text-sm font-semibold">Annotated Artwork Proof</span>
            <span className="text-xs text-slate-300">Callouts match Brief Row IDs</span>
          </div>
          <div className="proofing-surface p-4">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={getExportUrl(sessionId, "png")}
              alt="Annotated artwork with numbered revision callouts"
              className="w-full h-auto block rounded-lg shadow-2xl ring-1 ring-white/20 bg-white"
            />
          </div>
        </div>
      </div>
    </div>
  );
}
