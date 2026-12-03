import { FileText } from "lucide-react";
import { EmptyState, PageHeader } from "../components";

export function ResumeStudioPage() {
  return (
    <div>
      <PageHeader
        title="Resume Studio"
        description="Manage evidence-backed resume versions tailored to specific target jobs."
        badge="Empty"
      />
      <EmptyState
        icon={FileText}
        title="No resumes created yet"
        description="Resume templates, versioned snapshots, evidence records, and ATS reviews will be managed here once your profile and target roles are configured."
        phaseNote="Scheduled for Phase 2+: Resume Builder & Review Engine"
      />
    </div>
  );
}
