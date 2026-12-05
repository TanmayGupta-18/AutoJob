import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Info, Sparkles, Wand2 } from "lucide-react";
import { EmptyState, ErrorState, LoadingState, MatchCard, PageHeader } from "../components";
import { matchingService } from "../services/matchingService";
import type { MatchingStatus, MatchSummary } from "../types";

const MIN_SCORE_OPTIONS = [
  { value: 0, label: "All matches" },
  { value: 45, label: "Fair and above (45+)" },
  { value: 60, label: "Good and above (60+)" },
  { value: 75, label: "Strong only (75+)" },
];

const MAX_BATCH_ROUNDS = 20;

export function RecommendationsPage() {
  const [items, setItems] = useState<MatchSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [minScore, setMinScore] = useState(0);
  const [status, setStatus] = useState<MatchingStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [evaluating, setEvaluating] = useState(false);
  const [progress, setProgress] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await matchingService.getRecommendations({ min_score: minScore, limit: 50 });
      setItems(result.items);
      setTotal(result.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load recommendations.");
    } finally {
      setLoading(false);
    }
  }, [minScore]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    matchingService
      .getStatus()
      .then(setStatus)
      .catch(() => setStatus(null)); // status is informational; never block the page
  }, []);

  async function findMatches() {
    setEvaluating(true);
    setNotice(null);
    setError(null);
    let done = 0;
    let failed = 0;
    try {
      for (let round = 0; round < MAX_BATCH_ROUNDS; round += 1) {
        const result = await matchingService.evaluateBatch({ limit: 5 });
        done += result.evaluated;
        failed += result.failed.length;
        setProgress(`Evaluated ${done} job${done === 1 ? "" : "s"}… ${result.remaining} remaining`);
        if (result.remaining === 0 || result.evaluated === 0) break;
      }
      setNotice(
        done === 0 && failed === 0
          ? "All active jobs are already evaluated. Use “Re-evaluate” on a card after changing your profile."
          : `Evaluated ${done} job${done === 1 ? "" : "s"}${failed ? `; ${failed} failed (see server logs)` : ""}.`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Evaluation failed.");
    } finally {
      setEvaluating(false);
      setProgress(null);
    }
  }

  function handleUpdated(updated: MatchSummary) {
    setItems((prev) =>
      prev
        .map((m) => (m.job.id === updated.job.id ? updated : m))
        .sort((a, b) => b.overall_score - a.overall_score)
    );
  }

  const profileReady = status ? status.profile.exists : true;
  const reducedMode =
    status !== null && (!status.ai.llm_available || !status.ai.embeddings_configured);

  return (
    <div>
      <PageHeader
        title="Recommendations"
        description="Ranked job matches scored against your profile, skills, and experience."
        badge={total > 0 ? `${total} match${total === 1 ? "" : "es"}` : undefined}
        actions={
          <>
            <select
              aria-label="Minimum match score"
              value={minScore}
              onChange={(e) => setMinScore(Number(e.target.value))}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800"
            >
              {MIN_SCORE_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => void findMatches()}
              disabled={evaluating || !profileReady}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              <Wand2 className="h-3.5 w-3.5" aria-hidden="true" />
              {evaluating ? "Evaluating…" : "Find matches"}
            </button>
          </>
        }
      />

      {reducedMode && status && (
        <div className="mb-4 flex gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
          <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <p>
            Reduced accuracy mode:{" "}
            {!status.ai.llm_available && "no LLM provider is configured (Groq/OpenRouter), "}
            {!status.ai.embeddings_configured && "embeddings are not configured (Cloudflare), "}
            so matching uses exact keywords and basic rules. Set the API keys in <code>.env</code> to
            enable AI matching.
          </p>
        </div>
      )}
      {status && status.profile.exists && status.profile.skills_count === 0 && (
        <div className="mb-4 rounded-xl border border-slate-200 bg-white p-3 text-xs text-slate-700">
          Your profile has no skills yet. Requirements can't be verified and will show as{" "}
          <strong>unknown</strong> (not as gaps).{" "}
          <Link to="/profile" className="font-medium underline">
            Add skills or upload a resume
          </Link>
          .
        </div>
      )}
      {progress && (
        <p role="status" className="mb-4 text-xs text-slate-600">
          {progress}
        </p>
      )}
      {notice && <p className="mb-4 text-xs text-slate-600">{notice}</p>}
      {error && <div className="mb-4"><ErrorState message={error} onRetry={() => void load()} /></div>}

      {loading && items.length === 0 ? (
        <LoadingState message="Loading recommendations..." />
      ) : !error && items.length === 0 ? (
        <EmptyState
          icon={Sparkles}
          title="No recommendations generated yet"
          description={
            profileReady
              ? "Click “Find matches” to score the jobs in your marketplace against your profile. Nothing is shown until real jobs have been evaluated."
              : "Create your profile (upload a resume or add skills) and ingest some jobs, then generate matches."
          }
        />
      ) : (
        <div className="space-y-4">
          {items.map((m) => (
            <MatchCard key={m.job.id} match={m} onUpdated={handleUpdated} />
          ))}
        </div>
      )}
    </div>
  );
}
