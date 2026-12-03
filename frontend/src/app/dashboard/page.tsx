/*
 * WHAT THIS FILE IS FOR
 *   Protected Dashboard route `/dashboard`: hosts the original UploadWorkspace inside AppShell.
 *   Replaces the root `/` upload screen without modifying UploadWorkspace itself.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Next.js App Router route; ProtectedRoute (features/auth) lets signed-in users (or AUTH_BYPASS) through,
 *   then AppShell -> UploadWorkspace -> POST /sessions -> /sessions/{id}.
 *
 * ON THE FRONTEND
 *   The upload screen: artwork PDF, email, optional content sheet, or the bundled sample.
 */
import { ProtectedRoute } from "@/features/auth/ProtectedRoute";
import { AppShell } from "@/components/layout/AppShell";
import { UploadWorkspace } from "@/components/upload/UploadWorkspace";

export default function DashboardPage() {
  return (
    <ProtectedRoute>
      <AppShell
        activeStep="upload"
        title="New Artwork Change Request"
        subtitle="Upload the current packaging PDF and product-team email to generate a verified revision brief."
      >
        <UploadWorkspace />
      </AppShell>
    </ProtectedRoute>
  );
}
