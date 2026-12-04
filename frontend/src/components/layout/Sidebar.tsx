import {
  Briefcase,
  Compass,
  FileText,
  KanbanSquare,
  LayoutDashboard,
  Sparkles,
  User,
  X,
  type LucideIcon,
} from "lucide-react";
import { NavLink } from "react-router-dom";
import type { NavItem } from "../../types";
import { cn } from "../../utils/cn";

export interface SidebarNavItem extends NavItem {
  icon: LucideIcon;
}

export const APP_NAV_ITEMS: SidebarNavItem[] = [
  {
    label: "Dashboard",
    path: "/",
    description: "Workspace overview and system health",
    icon: LayoutDashboard,
  },
  {
    label: "Job Marketplace",
    path: "/jobs",
    description: "Ingested India-first job listings",
    icon: Briefcase,
  },
  {
    label: "Recommendations",
    path: "/recommendations",
    description: "Ranked job matches for your profile",
    icon: Sparkles,
  },
  {
    label: "Skill Intelligence",
    path: "/skills",
    description: "Market demand, co-occurrence, and gaps",
    icon: Compass,
  },
  {
    label: "Resume Studio",
    path: "/resumes",
    description: "Tailored resume versions and evidence",
    icon: FileText,
  },
  {
    label: "Application Tracker",
    path: "/applications",
    description: "Pipeline status and event history",
    icon: KanbanSquare,
  },
  {
    label: "My Profile",
    path: "/profile",
    description: "Candidate profile, CTC, and preferences",
    icon: User,
  },
];

export interface SidebarProps {
  isOpen: boolean;
  onClose: () => void;
}

export function Sidebar({ isOpen, onClose }: SidebarProps) {
  return (
    <>
      {isOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-900/40 backdrop-blur-[1px] lg:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        aria-label="Primary Navigation"
        className={cn(
          "fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-slate-200 bg-white transition-transform duration-200 lg:static lg:translate-x-0",
          isOpen ? "translate-x-0" : "-translate-x-full"
        )}
      >
        <div className="flex h-16 items-center justify-between border-b border-slate-200 px-5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-900 text-xs font-bold text-white">
              AJ
            </div>
            <div>
              <p className="text-sm font-semibold leading-tight text-slate-900">
                AI Job Assistant
              </p>
              <p className="text-[11px] font-medium text-slate-500">
                India-First Workspace
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close navigation menu"
            className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-700 lg:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
          {APP_NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.path}
                to={item.path}
                end={item.path === "/"}
                onClick={onClose}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                    isActive
                      ? "bg-slate-900 text-white"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="border-t border-slate-200 px-4 py-3">
          <p className="text-xs font-medium text-slate-700">Phase 1: Foundation</p>
          <p className="mt-0.5 text-[11px] text-slate-500">
            Single-user modular monolith
          </p>
        </div>
      </aside>
    </>
  );
}
