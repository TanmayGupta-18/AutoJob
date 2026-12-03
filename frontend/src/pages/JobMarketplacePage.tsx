import { Briefcase } from "lucide-react";
import { EmptyState, PageHeader } from "../components";

export function JobMarketplacePage() {
  return (
    <div>
      <PageHeader
        title="Job Marketplace"
        description="Browse and filter normalized job postings from Indian and remote-friendly sources."
        badge="Empty"
      />
      <EmptyState
        icon={Briefcase}
        title="No jobs ingested yet"
        description="Job ingestion pipelines are not enabled in Phase 1. Discovered listings from connected job sources will appear here once ingestion is configured."
        phaseNote="Scheduled for Phase 2: Job Discovery & Normalization"
      />
    </div>
  );
}
