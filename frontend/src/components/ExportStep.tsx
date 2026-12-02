"use client";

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

  const downloads: { fmt: "pdf" | "xlsx" | "csv" | "png"; title: string; desc: string; primary?: boolean }[] = [
    {
      fmt: "pdf",
      title: "Download Designer PDF",
      desc: "Six-column revision brief, Do-Not-Change list & annotated page thumbnail.",
      primary: true,
    },
    {
      fmt: "png",
      title: "Download Annotated PNG",
      desc: "High-resolution artwork with colour-coded numbered callouts.",
    },
    {
      fmt: "xlsx",
      title: "Download Excel (XLSX)",
      desc: "Multi-sheet tracker: Revision Brief, Do Not Change, Conflicts & Questions.",
    },
    {
      fmt: "csv",
      title: "Download CSV",
      desc: "Flat UTF-8 table for ERP, PLM, or project management import.",
    },
  ];

  return (
    <div className="space-y-6">
      {/* Finalized Banner + Counts */}
      <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-6 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full bg-emerald-700 px-3 py-0.5 text-xs font-semibold text-white">
            Finalized · v{finalVersion || 1}
          </div>
          <h2 className="mt-2 text-lg font-semibold text-slate-900">
            Designer Revision Brief Ready for Handoff
          </h2>
          <p className="text-sm text-slate-600 mt-0.5">
            Session <span className="font-mono">{sessionId}</span> is locked and audit-logged.
          </p>
        </div>
        <button
          type="button"
          onClick={onStartNew}
          className="shrink-0 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 cursor-pointer"
        >
          Start New Change Request
        </button>
      </div>

      {/* Metrics */}
      <div className="grid gap-3 sm:grid-cols-5">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Total Brief Rows</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">{rows.length}</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Accepted</div>
          <div className="mt-1 text-2xl font-bold text-emerald-700">{accepted}</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Edited</div>
          <div className="mt-1 text-2xl font-bold text-blue-700">{edited}</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Rejected / Manual</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">
            {rejected} / {manual}
          </div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <div className="text-xs text-slate-500">Do-Not-Change Groups</div>
          <div className="mt-1 text-2xl font-bold text-slate-900">{doNotChange.length}</div>
        </div>
      </div>

      {/* Download Buttons + Annotated PNG Preview */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-5 space-y-3">
          {downloads.map((d) => (
            <a
              key={d.fmt}
              href={getExportUrl(sessionId, d.fmt)}
              download
              className={`block rounded-xl border p-4 transition-colors ${
                d.primary
                  ? "border-blue-700 bg-blue-700 text-white hover:bg-blue-800"
                  : "border-slate-200 bg-white text-slate-900 hover:bg-slate-50"
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="text-sm font-semibold">{d.title}</span>
                <span className="font-mono text-xs uppercase opacity-80">.{d.fmt}</span>
              </div>
              <p className={`mt-1 text-xs ${d.primary ? "text-blue-100" : "text-slate-600"}`}>
                {d.desc}
              </p>
            </a>
          ))}
        </div>

        <div className="lg:col-span-7 rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">
              Annotated Artwork Preview
            </h3>
            <span className="text-xs text-slate-500">Callouts match Brief Row IDs</span>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-100 overflow-hidden">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={getExportUrl(sessionId, "png")}
              alt="Annotated artwork with numbered revision callouts"
              className="w-full h-auto block"
            />
          </div>
        </div>
      </div>
    </div>
  );
}
