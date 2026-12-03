/*
 * WHAT THIS FILE IS FOR
 *   Protected Dashboard route `/dashboard`: hosts the original UploadWorkspace inside AppShell.
 *   Replaces the root `/` upload screen without modifying UploadWorkspace itself.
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
