import { User } from "lucide-react";
import { EmptyState, PageHeader } from "../components";

export function ProfilePage() {
  return (
    <div>
      <PageHeader
        title="My Profile"
        description="Configure your candidate profile, Indian CTC expectations, notice period, and verified skills."
        badge="Empty"
      />
      <EmptyState
        icon={User}
        title="Profile not configured yet"
        description="Single-user profile editing and skill proficiency management will be enabled here in the next phase. No placeholder profile data has been inserted."
        phaseNote="Scheduled for Phase 2: Candidate Profile & Skill Setup"
      />
    </div>
  );
}
