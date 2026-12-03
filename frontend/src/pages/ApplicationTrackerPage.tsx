import { KanbanSquare } from "lucide-react";
import { EmptyState, PageHeader } from "../components";

export function ApplicationTrackerPage() {
  return (
    <div>
      <PageHeader
        title="Application Tracker"
        description="Track active job applications, resume versions used, and immutable status event history."
        badge="Empty"
      />
      <EmptyState
        icon={KanbanSquare}
        title="No applications tracked yet"
        description="Your application pipeline and stage transition timeline will appear here as you save and submit applications."
        phaseNote="Scheduled for Phase 2+: Application Lifecycle Management"
      />
    </div>
  );
}
