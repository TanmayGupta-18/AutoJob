import { Sparkles } from "lucide-react";
import { EmptyState, PageHeader } from "../components";

export function RecommendationsPage() {
  return (
    <div>
      <PageHeader
        title="Recommendations"
        description="Ranked job matches scored against your profile, skills, and CTC preferences."
        badge="Empty"
      />
      <EmptyState
        icon={Sparkles}
        title="No recommendations generated yet"
        description="Personalized job matching requires an active candidate profile and ingested job postings. No synthetic recommendations are displayed."
        phaseNote="Scheduled for Phase 2+: Job Matching & Ranking Engine"
      />
    </div>
  );
}
