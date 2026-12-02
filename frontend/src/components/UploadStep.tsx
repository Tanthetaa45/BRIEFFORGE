"use client";

import { useId, useMemo, useState } from "react";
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
          : "Could not reach the backend. Is `make backend` running on port 8000?",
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
    <div className="grid gap-6 lg:grid-cols-12">
      {/* Left: One-click Sample & Upload Form */}
      <div className="lg:col-span-7 space-y-5">
        <div className="rounded-xl border border-blue-200 bg-blue-50/70 p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Instant Hackathon Demo
            </h2>
            <p className="text-sm text-slate-600 mt-0.5">
              Run the full pipeline on the Dancing Fish <em>Berry Crunch</em> 480 g carton, email, and content sheet.
            </p>
          </div>
          <button
            type="button"
            onClick={handleSample}
            disabled={sampleLoading || submitting}
            className="shrink-0 inline-flex items-center justify-center rounded-lg bg-blue-700 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-blue-800 disabled:opacity-60 cursor-pointer"
          >
            {sampleLoading ? "Starting sample..." : "Try with the Dancing Fish sample"}
          </button>
        </div>

        <form
          onSubmit={handleSubmit}
          aria-labelledby="upload-form-title"
          className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-5"
          noValidate
        >
          <h2 id="upload-form-title" className="text-lg font-semibold text-slate-900">
            Or upload your own packaging brief
          </h2>

          {error && (
            <div
              id={errorId}
              role="status"
              aria-live="polite"
              className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
            >
              {error}
            </div>
          )}

          {/* Artwork PDF */}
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
              className={`rounded-lg border-2 border-dashed p-4 transition-colors ${
                draggingPdf
                  ? "border-blue-600 bg-blue-50"
                  : "border-slate-300 bg-slate-50/70 hover:border-slate-400"
              }`}
            >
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
                className="block w-full text-sm text-slate-700 file:mr-4 file:rounded-md file:border-0 file:bg-slate-900 file:px-3.5 file:py-2 file:text-xs file:font-semibold file:text-white hover:file:bg-slate-700 cursor-pointer"
              />
              <p className="mt-2 text-xs text-slate-500">
                {artwork
                  ? `Selected: ${artwork.name} (${Math.round(artwork.size / 1024)} KB)`
                  : "Drop a print-ready dieline PDF here or browse from disk."}
              </p>
            </div>
          </div>

          {/* Optional Content Sheet */}
          <div>
            <label htmlFor={sheetId} className="block text-sm font-medium text-slate-800 mb-1.5">
              Content Sheet XLSX <span className="text-slate-400 font-normal">(optional)</span>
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
              className={`rounded-lg border-2 border-dashed p-4 transition-colors ${
                draggingSheet
                  ? "border-blue-600 bg-blue-50"
                  : "border-slate-300 bg-slate-50/70 hover:border-slate-400"
              }`}
            >
              <input
                id={sheetId}
                name="sheet"
                type="file"
                accept=".xlsx,.xls"
                onChange={(ev) => setSheet(ev.target.files?.[0] ?? null)}
                className="block w-full text-sm text-slate-700 file:mr-4 file:rounded-md file:border-0 file:bg-slate-200 file:px-3.5 file:py-2 file:text-xs file:font-semibold file:text-slate-800 hover:file:bg-slate-300 cursor-pointer"
              />
              <p className="mt-2 text-xs text-slate-500">
                {sheet
                  ? `Selected: ${sheet.name} (${Math.round(sheet.size / 1024)} KB)`
                  : "Optional Excel spec sheet used to cross-check nutrition, honey %, and UPC."}
              </p>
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
              placeholder="Paste the brand manager's change-request email here..."
              className="w-full rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400"
            />
          </div>

          <div className="flex items-center justify-end gap-3 pt-1">
            <button
              type="submit"
              disabled={submitting || sampleLoading}
              className="inline-flex items-center justify-center rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-60 cursor-pointer"
            >
              {submitting ? "Uploading & starting..." : "Analyze Change Request"}
            </button>
          </div>
        </form>
      </div>

      {/* Right: Live Sentence Numbering Preview */}
      <div className="lg:col-span-5">
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm h-full flex flex-col">
          <div className="flex items-center justify-between gap-2 mb-3">
            <h3 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
              Sentence Traceability Preview
            </h3>
            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
              {sentences.length} {sentences.length === 1 ? "sentence" : "sentences"}
            </span>
          </div>
          <p className="text-xs text-slate-500 mb-4">
            Every brief row cites the exact sentence ID (<code className="font-mono">S1</code>,{" "}
            <code className="font-mono">S2</code>…) and verbatim quote from the email.
          </p>

          {sentences.length === 0 ? (
            <div className="flex-1 rounded-lg border border-dashed border-slate-200 bg-slate-50/60 p-6 flex items-center justify-center text-center text-sm text-slate-500">
              Type or paste an email on the left to preview numbered sentences, or launch the Dancing Fish sample.
            </div>
          ) : (
            <ol className="space-y-2.5 overflow-auto max-h-96 pr-1">
              {sentences.map((s, idx) => (
                <li
                  key={`${idx}-${s.slice(0, 12)}`}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm text-slate-800 flex gap-3"
                >
                  <span className="shrink-0 inline-flex h-6 items-center rounded bg-slate-900 px-2 font-mono text-xs font-semibold text-white">
                    S{idx + 1}
                  </span>
                  <span>{s}</span>
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
    </div>
  );
}
