"use client";

import { useEffect, useId, useMemo, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  FileSpreadsheet,
  FileText,
  Layers,
  ShieldCheck,
  Sparkles,
  UploadCloud,
} from "lucide-react";
import { ApiError, createSampleSession, createSession } from "@/lib/api";

interface UploadStepProps {
  onSessionStarted: (sessionId: string) => void;
}

function splitSentencesPreview(text: string): string[] {
  return text
    .trim()
    .split(/(?<=[.!?])\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

export function UploadStep({ onSessionStarted }: UploadStepProps) {
  const artworkId = useId();
  const sheetId = useId();
  const emailId = useId();
  const errorId = useId();

  const [artwork, setArtwork] = useState<File | null>(null);
  const [sheet, setSheet] = useState<File | null>(null);
  const [email, setEmail] = useState("");
  const [draggingPdf, setDraggingPdf] = useState(false);
  const [draggingSheet, setDraggingSheet] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [sampleLoading, setSampleLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [emailTouched, setEmailTouched] = useState(false);

  const sentences = useMemo(() => splitSentencesPreview(email), [email]);
  const emailInvalid = emailTouched && email.trim().length === 0;

  useEffect(() => {
    // Keep cursor clean; no auto side effects on mount.
  }, []);

  async function handleSample() {
    if (sampleLoading || submitting) return;
    setError(null);
    setSampleLoading(true);
    try {
      const { session_id } = await createSampleSession();
      onSessionStarted(session_id);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not reach the backend. Ensure FastAPI is running on port 8000.",
      );
      setSampleLoading(false);
    }
  }

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setEmailTouched(true);
    if (!artwork) {
      setError("Please select an artwork PDF before starting analysis.");
      document.getElementById(artworkId)?.focus();
      return;
    }
    if (!email.trim()) {
      setError("Please paste or type the change-request email.");
      document.getElementById(emailId)?.focus();
      return;
    }
    if (submitting || sampleLoading) return;

    setError(null);
    setSubmitting(true);
    try {
      const { session_id } = await createSession(artwork, email, sheet);
      onSessionStarted(session_id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Upload failed.");
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6 animate-panel-enter">
      {/* Hero Banner */}
      <section className="esko-hero rounded-2xl p-6 sm:p-8 text-white shadow-lg border border-slate-800/40 relative overflow-hidden">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-6 relative z-10">
          <div className="space-y-3 max-w-2xl">
            <div className="inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-sky-100 ring-1 ring-white/20">
              <span className="flex items-center gap-1" aria-hidden="true">
                <span className="h-2 w-2 rounded-full bg-cyan-400" />
                <span className="h-2 w-2 rounded-full bg-pink-400" />
                <span className="h-2 w-2 rounded-full bg-amber-300" />
                <span className="h-2 w-2 rounded-full bg-white" />
              </span>
              Esko AIForge · Pre-Press Artwork Intelligence
            </div>

            <h2 className="fluid-hero-title font-bold tracking-tight heading-balance text-white">
              Turn messy change emails into verified, press-ready revision briefs.
            </h2>
            <p className="text-sm text-slate-200 prose-pretty">
              BriefForge extracts live PDF dieline geometry, computes regulatory unit math, catches
              hidden nutrition &amp; claim ripple effects, and produces a human-approved six-column
              handoff brief with a strict Do-Not-Change locklist.
            </p>

            <div className="flex flex-wrap gap-2 pt-1 text-xs text-sky-100">
              <span className="inline-flex items-center gap-1.5 rounded-lg bg-white/10 px-2.5 py-1 ring-1 ring-white/15">
                <Layers className="h-3.5 w-3.5 text-cyan-300" aria-hidden="true" />
                15+ Packaging Ripple Rules
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-lg bg-white/10 px-2.5 py-1 ring-1 ring-white/15">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-300" aria-hidden="true" />
                Closed-World PDF Grounding
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-lg bg-white/10 px-2.5 py-1 ring-1 ring-white/15">
                <Sparkles className="h-3.5 w-3.5 text-amber-300" aria-hidden="true" />
                Full Audit Trail &amp; Exports
              </span>
            </div>
          </div>

          <div className="shrink-0 rounded-xl bg-white/10 p-5 ring-1 ring-white/20 backdrop-blur-xs lg:w-80 space-y-3">
            <div className="text-xs font-semibold uppercase tracking-wider text-sky-200">
              One-Click Sample Carton
            </div>
            <p className="text-xs text-slate-200 leading-relaxed">
              Load the Dancing Fish <em>Berry Crunch</em> 480 g dieline PDF, product email, and
              content sheet to see all 15 revision rows in action.
            </p>
            <button
              type="button"
              onClick={handleSample}
              disabled={sampleLoading || submitting}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-white px-4 py-3 text-sm font-semibold text-slate-900 shadow-sm hover:bg-sky-50 disabled:opacity-60 transition-colors cursor-pointer"
            >
              <Sparkles className="h-4 w-4 text-[#0072ce]" aria-hidden="true" />
              {sampleLoading ? "Launching sample..." : "Try with the Dancing Fish sample"}
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      </section>

      {/* Main Two-Column Upload + Traceability Grid */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <form
            onSubmit={handleSubmit}
            aria-labelledby="upload-form-title"
            className="rounded-2xl border border-slate-200/90 bg-white p-6 shadow-sm space-y-5"
            noValidate
          >
            <div className="flex items-center justify-between gap-2 border-b border-slate-100 pb-4">
              <div>
                <h3 id="upload-form-title" className="text-base font-semibold text-slate-900">
                  Upload Custom Packaging Brief
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Supports flat carton dieline PDFs, change-request emails, and optional Excel content sheets.
                </p>
              </div>
            </div>

            {error && (
              <div
                id={errorId}
                role="status"
                aria-live="polite"
                className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
              >
                <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-600" aria-hidden="true" />
                <span>{error}</span>
              </div>
            )}

            <div className="grid gap-4 sm:grid-cols-2">
              {/* Artwork PDF Dropzone */}
              <div>
                <label htmlFor={artworkId} className="block text-sm font-medium text-slate-800 mb-1.5">
                  Artwork PDF <span className="text-red-600" aria-hidden="true">*</span>
                </label>
                <div
                  onDragOver={(ev) => {
                    ev.preventDefault();
                    setDraggingPdf(true);
                  }}
                  onDragLeave={() => setDraggingPdf(false)}
                  onDrop={(ev) => {
                    ev.preventDefault();
                    setDraggingPdf(false);
                    const dropped = ev.dataTransfer.files?.[0];
                    if (dropped) {
                      setArtwork(dropped);
                      setError(null);
                    }
                  }}
                  className={`rounded-xl border-2 border-dashed p-4 transition-colors ${
                    draggingPdf
                      ? "border-[#0072ce] bg-sky-50"
                      : artwork
                        ? "border-emerald-300 bg-emerald-50/50"
                        : "border-slate-300 bg-slate-50/70 hover:border-slate-400"
                  }`}
                >
                  <div className="flex items-center gap-2.5 mb-2">
                    {artwork ? (
                      <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0" aria-hidden="true" />
                    ) : (
                      <UploadCloud className="h-5 w-5 text-[#0072ce] shrink-0" aria-hidden="true" />
                    )}
                    <span className="text-xs font-semibold text-slate-800 truncate">
                      {artwork ? artwork.name : "Drop dieline PDF"}
                    </span>
                  </div>
                  <input
                    id={artworkId}
                    name="artwork"
                    type="file"
                    accept=".pdf,application/pdf"
                    required
                    onChange={(ev) => {
                      setArtwork(ev.target.files?.[0] ?? null);
                      setError(null);
                    }}
                    className="block w-full text-xs text-slate-600 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-900 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-white hover:file:bg-slate-700 cursor-pointer"
                  />
                  <p className="mt-2 text-[11px] text-slate-500">
                    {artwork
                      ? `${Math.round(artwork.size / 1024)} KB ready`
                      : "Print-ready vector/text PDF"}
                  </p>
                </div>
              </div>

              {/* Optional Content Sheet Dropzone */}
              <div>
                <label htmlFor={sheetId} className="block text-sm font-medium text-slate-800 mb-1.5">
                  Content Sheet <span className="text-slate-400 font-normal">(optional)</span>
                </label>
                <div
                  onDragOver={(ev) => {
                    ev.preventDefault();
                    setDraggingSheet(true);
                  }}
                  onDragLeave={() => setDraggingSheet(false)}
                  onDrop={(ev) => {
                    ev.preventDefault();
                    setDraggingSheet(false);
                    const dropped = ev.dataTransfer.files?.[0];
                    if (dropped) {
                      setSheet(dropped);
                    }
                  }}
                  className={`rounded-xl border-2 border-dashed p-4 transition-colors ${
                    draggingSheet
                      ? "border-[#0072ce] bg-sky-50"
                      : sheet
                        ? "border-emerald-300 bg-emerald-50/50"
                        : "border-slate-300 bg-slate-50/70 hover:border-slate-400"
                  }`}
                >
                  <div className="flex items-center gap-2.5 mb-2">
                    <FileSpreadsheet
                      className={`h-5 w-5 shrink-0 ${sheet ? "text-emerald-600" : "text-slate-500"}`}
                      aria-hidden="true"
                    />
                    <span className="text-xs font-semibold text-slate-800 truncate">
                      {sheet ? sheet.name : "Drop XLSX spec sheet"}
                    </span>
                  </div>
                  <input
                    id={sheetId}
                    name="sheet"
                    type="file"
                    accept=".xlsx,.xls"
                    onChange={(ev) => setSheet(ev.target.files?.[0] ?? null)}
                    className="block w-full text-xs text-slate-600 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-200 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-slate-800 hover:file:bg-slate-300 cursor-pointer"
                  />
                  <p className="mt-2 text-[11px] text-slate-500">
                    {sheet
                      ? `${Math.round(sheet.size / 1024)} KB attached`
                      : "Cross-checks nutrition & UPC"}
                  </p>
                </div>
              </div>
            </div>

            {/* Email Textarea */}
            <div>
              <label htmlFor={emailId} className="block text-sm font-medium text-slate-800 mb-1.5">
                Change-Request Email <span className="text-red-600" aria-hidden="true">*</span>
              </label>
              <textarea
                id={emailId}
                name="email"
                rows={5}
                required
                aria-invalid={emailInvalid ? "true" : undefined}
                aria-describedby={emailInvalid ? errorId : undefined}
                value={email}
                onChange={(ev) => {
                  setEmail(ev.target.value);
                  if (error) setError(null);
                }}
                onBlur={() => setEmailTouched(true)}
                placeholder='e.g. "Hi team, we are moving Berry Crunch from 480 g to 600 g and replacing the honey with date syrup..."'
                className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400"
              />
            </div>

            <div className="flex items-center justify-end gap-3 pt-1">
              <button
                type="submit"
                disabled={submitting || sampleLoading}
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#0072ce] px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-[#005aa3] disabled:opacity-60 transition-colors cursor-pointer"
              >
                {submitting ? "Uploading & starting..." : "Analyze Change Request"}
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          </form>
        </div>

        {/* Right: Sentence Traceability Preview */}
        <div className="lg:col-span-5">
          <div className="rounded-2xl border border-slate-200/90 bg-white p-6 shadow-sm h-full flex flex-col">
            <div className="flex items-center justify-between gap-2 pb-3 border-b border-slate-100">
              <div className="flex items-center gap-2">
                <FileText className="h-4 w-4 text-[#0072ce]" aria-hidden="true" />
                <h3 className="text-sm font-semibold text-slate-900">
                  Sentence Traceability Preview
                </h3>
              </div>
              <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
                {sentences.length} {sentences.length === 1 ? "sentence" : "sentences"}
              </span>
            </div>
            <p className="text-xs text-slate-500 mt-3 mb-4 prose-pretty">
              Every requested change is anchored to an exact sentence ID (
              <code className="font-mono text-slate-700">S1</code>,{" "}
              <code className="font-mono text-slate-700">S2</code>…) and verbatim quote—never
              paraphrased or invented.
            </p>

            {sentences.length === 0 ? (
              <div className="flex-1 rounded-xl border border-dashed border-slate-200 bg-slate-50/70 p-6 flex flex-col items-center justify-center text-center gap-2 text-sm text-slate-500">
                <FileText className="h-8 w-8 text-slate-300" aria-hidden="true" />
                <span>
                  Paste a change request on the left to inspect numbered sentences, or launch the
                  Dancing Fish sample above.
                </span>
              </div>
            ) : (
              <ol className="space-y-2.5 overflow-auto max-h-96 pr-1">
                {sentences.map((s, idx) => (
                  <li
                    key={`${idx}-${s.slice(0, 12)}`}
                    className="rounded-xl border border-slate-200 bg-slate-50/80 p-3 text-sm text-slate-800 flex gap-3"
                  >
                    <span className="shrink-0 inline-flex min-h-6 items-center rounded-md bg-slate-900 px-2 font-mono text-xs font-semibold text-white">
                      S{idx + 1}
                    </span>
                    <span className="leading-relaxed">{s}</span>
                  </li>
                ))}
              </ol>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
