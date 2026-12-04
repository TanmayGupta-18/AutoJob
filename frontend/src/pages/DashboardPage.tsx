import {
  Activity,
  Briefcase,
  Database,
  FileText,
  KanbanSquare,
  RefreshCw,
  Server,
  Sparkles,
} from "lucide-react";
import { Link } from "react-router-dom";
import {
  Card,
  CardHeader,
  ErrorState,
  LoadingState,
  PageHeader,
  StatusBadge,
} from "../components";
import { useHealthStatus } from "../hooks";

const MODULE_PLACEHOLDERS = [
  {
    title: "Job Marketplace",
    description: "No job postings ingested yet.",
    path: "/jobs",
    icon: Briefcase,
  },
  {
    title: "Recommendations",
    description: "No job matches computed yet.",
    path: "/recommendations",
    icon: Sparkles,
  },
  {
    title: "Resume Studio",
    description: "No resume versions created yet.",
    path: "/resumes",
    icon: FileText,
  },
  {
    title: "Application Tracker",
    description: "No applications tracked yet.",
    path: "/applications",
    icon: KanbanSquare,
  },
];

export function DashboardPage() {
  const { data, loading, error, refresh } = useHealthStatus();

  return (
    <div className="space-y-6">
      <PageHeader
        title="Dashboard"
        description="System foundation status and workspace overview."
        badge="Phase 1"
        actions={
          <button
            type="button"
            onClick={() => void refresh()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-sm transition hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            Refresh Status
          </button>
        }
      />

      <section aria-label="Infrastructure Health" className="space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          Infrastructure Health
        </h2>

        {loading && !data && <LoadingState message="Checking backend, database, and pgvector..." />}

        {error && !data && (
          <ErrorState
            title="Backend connectivity issue"
            message={error}
            onRetry={() => void refresh()}
          />
        )}

        {data && (
          <div className="grid gap-4 sm:grid-cols-3">
            <Card>
              <CardHeader
                title="FastAPI Backend"
                subtitle="REST API v1"
                action={
                  <StatusBadge
                    label={data.api?.status === "ok" ? "Healthy" : "Unavailable"}
                    tone={data.api?.status === "ok" ? "success" : "error"}
                  />
                }
              />
              <div className="flex items-center gap-2 text-xs text-slate-600">
                <Server className="h-4 w-4 text-slate-400" aria-hidden="true" />
                <span>
                  {data.api
                    ? `${data.api.service} v${data.api.version} (${data.api.environment})`
                    : "Unable to reach /api/v1/health"}
                </span>
              </div>
            </Card>

            <Card>
              <CardHeader
                title="PostgreSQL"
                subtitle="Primary relational store"
                action={
                  <StatusBadge
                    label={data.database?.status === "ok" ? "Connected" : "Error"}
                    tone={data.database?.status === "ok" ? "success" : "error"}
                  />
                }
              />
              <div className="flex items-center gap-2 text-xs text-slate-600">
                <Database className="h-4 w-4 text-slate-400" aria-hidden="true" />
                <span>
                  {data.database?.status === "ok"
                    ? `Version ${data.database.server_version ?? "unknown"} (${data.database.latency_ms ?? "-"} ms)`
                    : data.database?.detail ?? "Database check failed"}
                </span>
              </div>
            </Card>

            <Card>
              <CardHeader
                title="pgvector Extension"
                subtitle="Semantic vector storage"
                action={
                  <StatusBadge
                    label={data.vector?.status === "ok" ? "Available" : "Unavailable"}
                    tone={data.vector?.status === "ok" ? "success" : "error"}
                  />
                }
              />
              <div className="flex items-center gap-2 text-xs text-slate-600">
                <Activity className="h-4 w-4 text-slate-400" aria-hidden="true" />
                <span>
                  {data.vector?.status === "ok"
                    ? `Extension v${data.vector.extension_version ?? "installed"}`
                    : data.vector?.detail ?? "pgvector check failed"}
                </span>
              </div>
            </Card>
          </div>
        )}
      </section>

      <section aria-label="Workspace Modules" className="space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          Workspace Modules
        </h2>
        <div className="grid gap-4 sm:grid-cols-2">
          {MODULE_PLACEHOLDERS.map((module) => {
            const Icon = module.icon;
            return (
              <Card key={module.path} className="flex flex-col justify-between">
                <div>
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2.5">
                      <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 text-slate-600">
                        <Icon className="h-4 w-4" aria-hidden="true" />
                      </div>
                      <h3 className="text-sm font-semibold text-slate-900">
                        {module.title}
                      </h3>
                    </div>
                    <StatusBadge label="Empty" tone="neutral" />
                  </div>
                  <p className="mt-3 text-sm text-slate-600">{module.description}</p>
                </div>
                <div className="mt-4 pt-3 border-t border-slate-100">
                  <Link
                    to={module.path}
                    className="text-xs font-medium text-slate-700 hover:text-slate-900"
                  >
                    Open {module.title} →
                  </Link>
                </div>
              </Card>
            );
          })}
        </div>
      </section>
    </div>
  );
}
