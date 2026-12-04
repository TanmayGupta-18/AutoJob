import { useCallback, useEffect, useState } from "react";
import { Briefcase, ExternalLink, FileUp, Link2, RefreshCw, Search } from "lucide-react";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { LoadingState } from "../components/ui/LoadingState";
import { PageHeader } from "../components/ui/PageHeader";
import {
  jobService,
  type JobDetail,
  type JobListItem,
} from "../services/jobService";
import { cn } from "../utils/cn";

type ImportMode = "text" | "url" | "pdf";

export function JobMarketplacePage() {
  const [query, setQuery] = useState("");
  const [location, setLocation] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [sort, setSort] = useState<"newest" | "oldest" | "company" | "title">("newest");
  const [jobs, setJobs] = useState<JobListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<JobDetail | null>(null);
  const [importMode, setImportMode] = useState<ImportMode>("text");
  const [importText, setImportText] = useState("");
  const [importUrl, setImportUrl] = useState("");
  const [importBusy, setImportBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const loadJobs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await jobService.listJobs({
        q: query || undefined,
        location: location || undefined,
        source: sourceFilter || undefined,
        active_only: true,
        page: 1,
        page_size: 30,
        sort,
      });
      setJobs(result.items);
      setTotal(result.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load jobs.");
    } finally {
      setLoading(false);
    }
  }, [query, location, sourceFilter, sort]);

  useEffect(() => {
    void loadJobs();
  }, [loadJobs]);

  async function handleProviderSearch() {
    setSearching(true);
    setNotice(null);
    setError(null);
    try {
      const result = await jobService.searchJobs({
        query: query || undefined,
        location: location || undefined,
        persist: true,
        results_per_page: 20,
      });
      const skipped = result.sources_skipped.length
        ? ` Skipped (unconfigured): ${result.sources_skipped.join(", ")}.`
        : "";
      const errs =
        result.errors.length > 0
          ? ` Provider errors: ${result.errors.map((e) => e.source).join(", ")}.`
          : "";
      setNotice(
        `Queried ${result.sources_queried.join(", ") || "none"}; persisted ${result.persisted} new jobs.${skipped}${errs}`
      );
      await loadJobs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed.");
    } finally {
      setSearching(false);
    }
  }

  async function openJob(id: string) {
    try {
      const detail = await jobService.getJob(id);
      setSelected(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load job detail.");
    }
  }

  async function handleImport() {
    setImportBusy(true);
    setNotice(null);
    setError(null);
    try {
      if (importMode === "text") {
        const result = await jobService.importText(importText);
        setNotice(
          `Imported "${result.role_title || "Untitled"}" at ${result.company_name || "Unknown"}.`
        );
        if (result.job) setSelected(result.job);
      } else if (importMode === "url") {
        const result = await jobService.importUrl(importUrl);
        setNotice(`Imported JD from URL.`);
        if (result.job) setSelected(result.job);
      }
      await loadJobs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Import failed.");
    } finally {
      setImportBusy(false);
    }
  }

  async function handlePdf(file: File | null) {
    if (!file) return;
    setImportBusy(true);
    setNotice(null);
    setError(null);
    try {
      const result = await jobService.importPdf(file);
      setNotice(`Imported PDF JD: ${result.role_title || "Untitled role"}.`);
      if (result.job) setSelected(result.job);
      await loadJobs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "PDF import failed.");
    } finally {
      setImportBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Job Marketplace"
        description="India-first job discovery across configured providers, plus JD Reader for URL, PDF, and pasted text."
      />

      <Card className="space-y-4 p-4">
        <div className="grid gap-3 md:grid-cols-4">
          <label className="block text-sm">
            <span className="mb-1 block text-slate-600">Keywords</span>
            <input
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. Python FastAPI"
            />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block text-slate-600">Location</span>
            <input
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              placeholder="e.g. Bengaluru"
            />
          </label>
          <label className="block text-sm">
            <span className="mb-1 block text-slate-600">Source filter</span>
            <select
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value)}
            >
              <option value="">All stored</option>
              <option value="adzuna">Adzuna</option>
              <option value="greenhouse">Greenhouse</option>
              <option value="lever">Lever</option>
              <option value="jd_reader">JD Reader</option>
            </select>
          </label>
          <label className="block text-sm">
            <span className="mb-1 block text-slate-600">Sort</span>
            <select
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              value={sort}
              onChange={(e) => setSort(e.target.value as typeof sort)}
            >
              <option value="newest">Newest</option>
              <option value="oldest">Oldest</option>
              <option value="company">Company</option>
              <option value="title">Title</option>
            </select>
          </label>
          <div className="flex items-end gap-2">
            <button
              type="button"
              onClick={() => void loadJobs()}
              className="inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm hover:bg-slate-50"
            >
              <Search className="h-4 w-4" />
              Filter stored
            </button>
            <button
              type="button"
              disabled={searching}
              onClick={() => void handleProviderSearch()}
              className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-sm text-white hover:bg-slate-800 disabled:opacity-60"
            >
              <RefreshCw className={cn("h-4 w-4", searching && "animate-spin")} />
              Search providers
            </button>
          </div>
        </div>
        {notice ? <p className="text-sm text-emerald-700">{notice}</p> : null}
        {error ? <ErrorState title="Something went wrong" message={error} /> : null}
      </Card>

      <div className="grid gap-6 lg:grid-cols-5">
        <div className="space-y-3 lg:col-span-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-800">
              Stored jobs ({total})
            </h2>
          </div>
          {loading ? (
            <LoadingState message="Loading jobs…" />
          ) : jobs.length === 0 ? (
            <EmptyState
              icon={Briefcase}
              title="No jobs ingested yet"
              description="Run a provider search (requires configured API keys/tokens) or import a JD via the reader panel."
            />
          ) : (
            <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
              {jobs.map((job) => (
                <li key={job.id}>
                  <button
                    type="button"
                    onClick={() => void openJob(job.id)}
                    className={cn(
                      "w-full px-4 py-3 text-left hover:bg-slate-50",
                      selected?.id === job.id && "bg-slate-50"
                    )}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <p className="font-medium text-slate-900">{job.title}</p>
                        <p className="text-sm text-slate-600">
                          {job.company_name}
                          {job.company_name_is_heuristic ? " (unverified)" : ""}
                          {job.location_city ? ` · ${job.location_city}` : ""}
                          {job.country ? ` · ${job.country}` : ""}
                        </p>
                      </div>
                      <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
                        {job.source}
                      </span>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="space-y-4 lg:col-span-2">
          <Card className="space-y-3 p-4">
            <h2 className="text-sm font-semibold text-slate-800">JD Reader</h2>
            <div className="flex gap-2 text-sm">
              {(["text", "url", "pdf"] as ImportMode[]).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => setImportMode(mode)}
                  className={cn(
                    "rounded-md px-2 py-1 capitalize",
                    importMode === mode ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700"
                  )}
                >
                  {mode}
                </button>
              ))}
            </div>
            {importMode === "text" ? (
              <textarea
                className="h-40 w-full rounded-md border border-slate-300 p-2 text-sm"
                value={importText}
                onChange={(e) => setImportText(e.target.value)}
                placeholder="Paste a full job description…"
              />
            ) : null}
            {importMode === "url" ? (
              <input
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                value={importUrl}
                onChange={(e) => setImportUrl(e.target.value)}
                placeholder="https://…"
              />
            ) : null}
            {importMode === "pdf" ? (
              <label className="flex cursor-pointer items-center gap-2 rounded-md border border-dashed border-slate-300 px-3 py-6 text-sm text-slate-600 hover:bg-slate-50">
                <FileUp className="h-4 w-4" />
                Choose PDF
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  className="hidden"
                  onChange={(e) => void handlePdf(e.target.files?.[0] ?? null)}
                />
              </label>
            ) : null}
            {importMode !== "pdf" ? (
              <button
                type="button"
                disabled={importBusy}
                onClick={() => void handleImport()}
                className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-sm text-white disabled:opacity-60"
              >
                {importMode === "url" ? <Link2 className="h-4 w-4" /> : null}
                Import JD
              </button>
            ) : null}
          </Card>

          <Card className="space-y-3 p-4">
            <h2 className="text-sm font-semibold text-slate-800">Job detail</h2>
            {!selected ? (
              <p className="text-sm text-slate-500">Select a job to view the full description.</p>
            ) : (
              <div className="space-y-2 text-sm">
                <p className="text-base font-semibold text-slate-900">{selected.title}</p>
                <p className="text-slate-600">
                  {selected.company_name}
                  {selected.location_city ? ` · ${selected.location_city}` : ""}
                </p>
                <p className="text-xs uppercase tracking-wide text-slate-500">
                  Source: {selected.source}
                </p>
                {selected.apply_url ? (
                  <a
                    href={selected.apply_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-sky-700 hover:underline"
                  >
                    Application link <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                ) : null}
                <div className="max-h-80 overflow-y-auto whitespace-pre-wrap rounded-md bg-slate-50 p-3 text-slate-800">
                  {selected.description_text}
                </div>
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

export default JobMarketplacePage;
