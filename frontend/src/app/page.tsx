/*
 * WHAT THIS FILE IS FOR
 *   Home route `/`: the upload screen.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Renders AppShell -> UploadWorkspace, which POSTs /sessions (lib/api.ts) and navigates to /sessions/{id}.
 *
 * ON THE FRONTEND
 *   The first screen: drop the artwork PDF, paste the email, optionally add the content sheet, or try the sample.
 */
import { AppShell } from "@/components/layout/AppShell";
import { UploadWorkspace } from "@/components/upload/UploadWorkspace";

export default function UploadPage() {
  return (
    <AppShell
      activeStep="upload"
      title="New Artwork Change Request"
      subtitle="Upload the current packaging PDF and product-team email to generate a verified revision brief."
    >
      <UploadWorkspace />
    </AppShell>
  );
}
