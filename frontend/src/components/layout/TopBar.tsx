import { Menu } from "lucide-react";
import { StatusBadge } from "../ui/StatusBadge";

export interface TopBarProps {
  onOpenMenu: () => void;
  apiHealthy: boolean | null;
}

export function TopBar({ onOpenMenu, apiHealthy }: TopBarProps) {
  const badgeTone =
    apiHealthy === null ? "neutral" : apiHealthy ? "success" : "error";
  const badgeLabel =
    apiHealthy === null
      ? "Checking API"
      : apiHealthy
        ? "API Connected"
        : "API Disconnected";

  return (
    <header className="flex h-16 shrink-0 items-center justify-between border-b border-slate-200 bg-white px-4 sm:px-6">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onOpenMenu}
          aria-label="Open navigation menu"
          className="rounded-lg border border-slate-200 p-2 text-slate-600 hover:bg-slate-50 lg:hidden"
        >
          <Menu className="h-4 w-4" />
        </button>
        <span className="text-xs font-medium uppercase tracking-wider text-slate-500">
          Personal Career OS
        </span>
      </div>

      <div className="flex items-center gap-3">
        <StatusBadge label={badgeLabel} tone={badgeTone} />
      </div>
    </header>
  );
}
