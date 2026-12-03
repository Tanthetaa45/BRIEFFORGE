/*
 * WHAT THIS FILE IS FOR
 *   The upload form: artwork PDF, email text, optional content sheet, or 'use the sample'.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Rendered by app/dashboard/page.tsx; POSTs /sessions or /sessions/sample (lib/api.ts), stores the session in
 *   lib/session-context.tsx, then navigates to /sessions/{id}.
 *
 * ON THE FRONTEND
 *   The first screen's form and its Start button.
 */
"use client";

import { ArrowRight, FileText, PackageCheck, Upload } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import type { ChangeEvent, FormEvent } from "react";
import { ApiError, createSampleSession, createSession } from "@/lib/api";
import { useSession } from "@/lib/session-context";
import { Alert } from "@/components/ui/Alert";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader } from "@/components/ui/Card";
import { FileDropzone } from "./FileDropzone";

const EMAIL_PLACEHOLDER =
  'Example: "Hi team, we are moving Berry Crunch from 480 g to 600 g from the next production run. We are also simplifying the recipe: the oil is now sunflower oil only, and we are replacing the honey with date syrup. Please replace the tagline and leave the barcode empty until GS1 sends the new code."';

export function UploadWorkspace() {
  const router = useRouter();
  const { setActiveSession } = useSession();
  const emailFileInputRef = useRef<HTMLInputElement>(null);

  const [artworkFile, setArtworkFile] = useState<File | null>(null);
  const [sheetFile, setSheetFile] = useState<File | null>(null);
  const [emailText, setEmailText] = useState("");
  const [emailFileError, setEmailFileError] = useState<string | null>(null);

  const [submittingUpload, setSubmittingUpload] = useState(false);
  const [submittingSample, setSubmittingSample] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);

  const isBusy = submittingUpload || submittingSample;
  const trimmedEmail = emailText.trim();
  const canSubmit = Boolean(artworkFile) && trimmedEmail.length > 0 && !isBusy;

  const handleLoadEmailFile = async (e: ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0];
    e.target.value = "";
    if (!selected) return;

    if (!selected.name.toLowerCase().endsWith(".txt")) {
      setEmailFileError("Please select a plain-text (.txt) file for the email body.");
      return;
    }
    if (selected.size === 0) {
      setEmailFileError(`Selected file "${selected.name}" is empty.`);
      return;
    }

    try {
      const content = await selected.text();
      if (!content.trim()) {
        setEmailFileError(`Selected file "${selected.name}" contains no text.`);
        return;
      }
      setEmailFileError(null);
      setApiError(null);
      setEmailText(content);
    } catch {
      setEmailFileError("Unable to read the selected text file.");
    }
  };

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!artworkFile || !trimmedEmail || isBusy) return;

    setApiError(null);
    setSubmittingUpload(true);
    try {
      const { session_id } = await createSession({
        artwork: artworkFile,
        email: trimmedEmail,
        sheet: sheetFile,
      });
      setActiveSession({
        sessionId: session_id,
        isSample: false,
        artworkName: artworkFile.name,
        sheetName: sheetFile?.name ?? null,
        createdAt: new Date().toISOString(),
      });
      router.push(`/sessions/${encodeURIComponent(session_id)}`);
    } catch (err) {
      if (err instanceof ApiError) {
        setApiError(err.message);
      } else {
        setApiError("An unexpected error occurred while creating the session.");
      }
      setSubmittingUpload(false);
    }
  };

  const handleStartSample = async () => {
    if (isBusy) return;

    setApiError(null);
    setSubmittingSample(true);
    try {
      const { session_id } = await createSampleSession();
      setActiveSession({
        sessionId: session_id,
        isSample: true,
        artworkName: "artwork.pdf (Dancing Fish Berry Crunch 480 g)",
        sheetName: "content_sheet.xlsx",
        createdAt: new Date().toISOString(),
      });
      router.push(`/sessions/${encodeURIComponent(session_id)}`);
    } catch (err) {
      if (err instanceof ApiError) {
        setApiError(err.message);
      } else {
        setApiError("Unable to start the sample session.");
      }
      setSubmittingSample(false);
    }
  };

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
      {/* Main Upload Form */}
      <div className="space-y-6 lg:col-span-2">
        {apiError ? (
          <Alert tone="error" title="Could not create session">
            {apiError}
          </Alert>
        ) : null}

        <form onSubmit={handleSubmit} className="space-y-6" noValidate>
          <Card>
            <CardHeader
              title="1. Packaging Artwork & Master Copy"
              description="Upload the current print-ready artwork PDF and an optional content sheet for cross-checking."
              badge={<Badge tone="accent">Required PDF</Badge>}
            />
            <div className="space-y-5 p-6">
              <FileDropzone
                label="Packaging Artwork PDF"
                helperText="Flat dieline or multi-page artwork PDF with live text layer."
                accept=".pdf,application/pdf"
                allowedExtensions={[".pdf"]}
                file={artworkFile}
                required
                disabled={isBusy}
                iconKind="pdf"
                onFileSelect={(f) => {
                  setArtworkFile(f);
                  setApiError(null);
                }}
              />

              <FileDropzone
                label="Content Sheet"
                helperText="Brand master copy spreadsheet (XLSX) to detect artwork-vs-sheet conflicts."
                accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                allowedExtensions={[".xlsx"]}
                file={sheetFile}
                disabled={isBusy}
                iconKind="xlsx"
                onFileSelect={(f) => {
                  setSheetFile(f);
                  setApiError(null);
                }}
              />
            </div>
          </Card>

          <Card>
            <CardHeader
              title="2. Product-Change Request Email"
              description="Paste the brand or product team's change request verbatim, or load a .txt file."
              badge={<Badge tone="accent">Required</Badge>}
              action={
                <>
                  <input
                    ref={emailFileInputRef}
                    type="file"
                    accept=".txt,text/plain"
                    disabled={isBusy}
                    onChange={(e) => void handleLoadEmailFile(e)}
                    className="sr-only"
                  />
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={isBusy}
                    icon={<Upload className="h-3.5 w-3.5" />}
                    onClick={() => emailFileInputRef.current?.click()}
                  >
                    Load .txt
                  </Button>
                </>
              }
            />
            <div className="space-y-2.5 p-6">
              <label htmlFor="change-email-input" className="sr-only">
                Product-change request email text
              </label>
              <textarea
                id="change-email-input"
                rows={7}
                value={emailText}
                disabled={isBusy}
                onChange={(e) => {
                  setEmailText(e.target.value);
                  setEmailFileError(null);
                  setApiError(null);
                }}
                placeholder={EMAIL_PLACEHOLDER}
                className="w-full rounded-lg border border-line-strong bg-surface-input px-3.5 py-3 text-sm leading-relaxed text-ink placeholder:text-ink-subtle focus:border-accent focus:outline-none focus:ring-2 focus:ring-ring-focus disabled:bg-surface-disabled disabled:text-ink-muted"
              />
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-muted">
                <span>Every requested quote is traced verbatim back to this text.</span>
                <span className="font-mono text-[11px]">{trimmedEmail.length} chars</span>
              </div>
              {emailFileError ? (
                <p role="alert" className="text-xs font-medium text-error-text">
                  {emailFileError}
                </p>
              ) : null}
            </div>
          </Card>

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface px-6 py-4">
            <div className="text-xs text-ink-muted">
              {!artworkFile && !trimmedEmail
                ? "Add an artwork PDF and change-request email to continue."
                : !artworkFile
                  ? "Select an artwork PDF to continue."
                  : !trimmedEmail
                    ? "Enter the change-request email text to continue."
                    : "Inputs ready. Files are validated and registered on the backend."}
            </div>
            <Button
              type="submit"
              variant="primary"
              size="lg"
              disabled={!canSubmit}
              loading={submittingUpload}
              icon={<ArrowRight className="h-4 w-4" />}
            >
              {submittingUpload ? "Creating session…" : "Create Session & Continue"}
            </Button>
          </div>
        </form>
      </div>

      {/* Right Reference Column */}
      <div className="space-y-6">
        <Card>
          <CardHeader
            title="Start with Bundled Sample"
            description="Run the real backend pipeline on the Dancing Fish Berry Crunch 480 g carton."
            badge={<Badge tone="neutral">1-Click</Badge>}
          />
          <div className="space-y-4 p-6">
            <dl className="space-y-2.5 text-xs">
              <div className="flex items-start gap-2.5">
                <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-subtle" />
                <div>
                  <dt className="font-medium text-ink">Artwork PDF</dt>
                  <dd className="text-ink-muted">Dancing Fish Berry Crunch 480 g flat dieline</dd>
                </div>
              </div>
              <div className="flex items-start gap-2.5">
                <PackageCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-subtle" />
                <div>
                  <dt className="font-medium text-ink">Included Inputs</dt>
                  <dd className="text-ink-muted">
                    5-change product email + US content sheet (with real sheet-vs-artwork conflicts)
                  </dd>
                </div>
              </div>
            </dl>

            <Button
              variant="secondary"
              size="md"
              className="w-full"
              disabled={isBusy}
              loading={submittingSample}
              icon={<ArrowRight className="h-4 w-4" />}
              onClick={() => void handleStartSample()}
            >
              {submittingSample ? "Starting sample…" : "Launch Sample Session"}
            </Button>
          </div>
        </Card>

        <Card>
          <CardHeader title="What Happens Next" />
          <ol className="space-y-3 p-6 text-xs leading-relaxed text-ink-secondary">
            <li className="flex gap-2.5">
              <span className="font-mono font-semibold text-ink">01</span>
              <span>
                PyMuPDF extracts every live text block, panel boundary, and vector barcode with
                exact PDF coordinates.
              </span>
            </li>
            <li className="flex gap-2.5">
              <span className="font-mono font-semibold text-ink">02</span>
              <span>
                The agent locates requested changes, computes knock-on ripple effects, and flags
                conflicts or missing lab values.
              </span>
            </li>
            <li className="flex gap-2.5">
              <span className="font-mono font-semibold text-ink">03</span>
              <span>
                You review and approve every brief row before exporting designer-ready PDF, XLSX,
                CSV, and annotated PNG files.
              </span>
            </li>
          </ol>
        </Card>
      </div>
    </div>
  );
}
