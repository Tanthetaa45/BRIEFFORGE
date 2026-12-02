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
