import { Compass } from "lucide-react";
import { EmptyState, PageHeader } from "../components";

export function SkillIntelligencePage() {
  return (
    <div>
      <PageHeader
        title="Skill Intelligence"
        description="Market demand trends, skill co-occurrence graphs, and personal skill gap analysis."
        badge="Empty"
      />
      <EmptyState
        icon={Compass}
        title="No market intelligence snapshots yet"
        description="Skill demand statistics and gap analyses will be computed from real ingested job descriptions rather than placeholder data."
        phaseNote="Scheduled for Phase 2+: Skill Intelligence & Market Snapshots"
      />
    </div>
  );
}
