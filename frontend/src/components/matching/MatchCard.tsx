import { useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ExternalLink,
  HelpCircle,
  Lightbulb,
  MinusCircle,
  RefreshCw,
  XCircle,
} from "lucide-react";
import { matchingService } from "../../services/matchingService";
import type {
  MatchAssessment,
  MatchDetail,
  MatchLabel,
  MatchSummary,
  MatchVerdict,
} from "../../types";
import { cn } from "../../utils/cn";
import { Card } from "../ui/Card";

const LABEL_STYLE: Record<MatchLabel, string> = {
  strong: "border-emerald-200 bg-emerald-50 text-emerald-700",
  good: "border-sky-200 bg-sky-50 text-sky-700",
  fair: "border-amber-200 bg-amber-50 text-amber-700",
  low: "border-slate-200 bg-slate-100 text-slate-600",
};

const VERDICT_META: Record<
  MatchVerdict,
  { title: string; hint: string; chip: string; icon: typeof CheckCircle2 }
> = {
  MATCHED: {
    title: "Matched",
    hint: "Evidence found in your profile",
    chip: "border-emerald-200 bg-emerald-50 text-emerald-800",
    icon: CheckCircle2,
  },
  PARTIAL: {
    title: "Partial",
    hint: "Related or shallower evidence",
    chip: "border-amber-200 bg-amber-50 text-amber-800",
    icon: MinusCircle,
  },
  MISSING: {
    title: "Missing",
    hint: "Confirmed gap",
    chip: "border-rose-200 bg-rose-50 text-rose-800",
    icon: XCircle,
  },
  UNKNOWN: {
    title: "Unknown",
    hint: "Not verifiable from your profile — not counted as a gap",
    chip: "border-slate-200 bg-slate-50 text-slate-700",
    icon: HelpCircle,
  },
};

const VERDICT_ORDER: MatchVerdict[] = ["MISSING", "PARTIAL", "UNKNOWN", "MATCHED"];

const PRIORITY_STYLE: Record<string, string> = {
  high: "bg-rose-100 text-rose-700",
  medium: "bg-amber-100 text-amber-700",
  low: "bg-slate-100 text-slate-600",
};

function formatLocation(job: MatchSummary["job"]): string {
  return [job.location_city, job.location_state].filter(Boolean).join(", ");
}

export function ScoreBadge({ score, label }: { score: number; label: MatchLabel }) {
  return (
    <div
      className={cn(
        "flex h-16 w-16 shrink-0 flex-col items-center justify-center rounded-xl border",
        LABEL_STYLE[label]
      )}
      aria-label={`Match score ${Math.round(score)} percent, ${label} match`}
    >
      <span className="text-xl font-semibold leading-none">{Math.round(score)}%</span>
      <span className="mt-1 text-[10px] font-medium uppercase tracking-wide">{label}</span>
    </div>
  );
}

function ComponentBars({ detail }: { detail: MatchDetail }) {
  return (
    <div className="space-y-2">
      {detail.components.map((c) => (
        <div key={c.name}>
          <div className="flex items-baseline justify-between text-xs">
            <span className="font-medium capitalize text-slate-800">{c.name}</span>
            <span className="text-slate-500">
              {c.score === null ? "n/a" : `${Math.round(c.score)}%`}
              {c.score !== null && ` · weight ${Math.round(c.effective_weight * 100)}%`}
            </span>
          </div>
          <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-100">
            <div
              className="h-full rounded-full bg-slate-700"
              style={{ width: `${c.score ?? 0}%` }}
            />
          </div>
          {c.note && <p className="mt-0.5 text-xs text-slate-500">{c.note}</p>}
        </div>
      ))}
    </div>
  );
}

function AssessmentRow({ a }: { a: MatchAssessment }) {
  const meta = VERDICT_META[a.verdict];
  const Icon = meta.icon;
  return (
    <li className="rounded-lg border border-slate-200 p-2.5">
      <div className="flex flex-wrap items-center gap-2">
        <span
          className={cn(
            "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium",
            meta.chip
          )}
        >
          <Icon className="h-3 w-3" aria-hidden="true" />
          {meta.title}
        </span>
        <span className="text-sm font-medium text-slate-900">{a.requirement}</span>
        <span className="text-xs text-slate-500">
          {a.importance}
          {a.kind === "qualification" ? " · qualification" : ""}
        </span>
      </div>
      {a.reasoning && <p className="mt-1.5 text-xs text-slate-600">{a.reasoning}</p>}
      {a.evidence.length > 0 && (
        <ul className="mt-1.5 space-y-1">
          {a.evidence.map((e, i) => (
            <li key={i} className="rounded bg-slate-50 px-2 py-1 text-xs text-slate-600">
              <span className="font-medium text-slate-700">
                {e.source}: {e.label}
              </span>
              {e.snippet && <span> — {e.snippet}</span>}
              {typeof e.similarity === "number" && (
                <span className="text-slate-400"> (similarity {e.similarity.toFixed(2)})</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

function DetailPanel({ detail }: { detail: MatchDetail }) {
  return (
    <div className="mt-4 space-y-5 border-t border-slate-200 pt-4">
      {detail.warnings.length > 0 && (
        <ul className="space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
          {detail.warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}

      <section>
        <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
          Score breakdown
        </h4>
        <ComponentBars detail={detail} />
        <p className="mt-2 text-xs text-slate-500">
          Confidence {Math.round(detail.confidence * 100)}% of requirements could be verified from
          your profile.
        </p>
      </section>

      <section>
        <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
          Requirements &amp; evidence
        </h4>
        {VERDICT_ORDER.map((verdict) => {
          const rows = detail.assessments.filter((a) => a.verdict === verdict);
          if (rows.length === 0) return null;
          return (
            <div key={verdict} className="mb-3">
              <p className="mb-1.5 text-xs text-slate-500">
                <span className="font-medium text-slate-700">
                  {VERDICT_META[verdict].title} ({rows.length})
                </span>{" "}
                — {VERDICT_META[verdict].hint}
              </p>
              <ul className="space-y-2">
                {rows.map((a) => (
                  <AssessmentRow key={`${a.kind}:${a.requirement}`} a={a} />
                ))}
              </ul>
            </div>
          );
        })}
      </section>

      <section>
        <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
          Recommended actions
        </h4>
        <ul className="space-y-2">
          {detail.actions.map((action) => (
            <li key={action.title} className="flex gap-2.5 rounded-lg border border-slate-200 p-2.5">
              <Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" aria-hidden="true" />
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium text-slate-900">{action.title}</span>
                  <span
                    className={cn(
                      "rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase",
                      PRIORITY_STYLE[action.priority] ?? PRIORITY_STYLE.low
                    )}
                  >
                    {action.priority}
                  </span>
                </div>
                <p className="mt-0.5 text-xs text-slate-600">{action.detail}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

export interface MatchCardProps {
  match: MatchSummary;
  onUpdated?: (updated: MatchSummary) => void;
}

export function MatchCard({ match, onUpdated }: MatchCardProps) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState<MatchDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { job, counts } = match;

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (next && !detail) {
      setLoading(true);
      setError(null);
      try {
        setDetail(await matchingService.getMatch(job.id));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load match details.");
      } finally {
        setLoading(false);
      }
    }
  }

  async function reevaluate() {
    setBusy(true);
    setError(null);
    try {
      const fresh = await matchingService.evaluateJob(job.id, true);
      setDetail(fresh);
      onUpdated?.(fresh);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Re-evaluation failed.");
    } finally {
      setBusy(false);
    }
  }

  const meta = [formatLocation(job), job.work_mode, job.employment_type, job.salary_raw]
    .filter(Boolean)
    .join(" · ");

  return (
    <Card>
      <article aria-label={`${job.title} at ${job.company_name}`}>
        <div className="flex items-start gap-4">
          <ScoreBadge score={match.overall_score} label={match.label} />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-base font-semibold text-slate-900">{job.title}</h3>
              {match.is_stale && (
                <span className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-700">
                  Profile or job changed — re-evaluate
                </span>
              )}
            </div>
            <p className="text-sm text-slate-600">
              {job.company_name}
              {meta && <span className="text-slate-400"> · {meta}</span>}
            </p>
            <p className="mt-2 text-sm text-slate-700">{match.summary}</p>

            <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
              {VERDICT_ORDER.slice()
                .reverse()
                .map((v) => (
                  <span
                    key={v}
                    className={cn("rounded-full border px-2 py-0.5 font-medium", VERDICT_META[v].chip)}
                    title={VERDICT_META[v].hint}
                  >
                    {counts[v.toLowerCase() as keyof typeof counts]} {VERDICT_META[v].title.toLowerCase()}
                  </span>
                ))}
            </div>

            {!open && match.top_actions.length > 0 && (
              <ul className="mt-2 list-disc space-y-0.5 pl-5 text-xs text-slate-600">
                {match.top_actions.map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void toggle()}
            aria-expanded={open}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50"
          >
            <ChevronDown
              className={cn("h-3.5 w-3.5 transition", open && "rotate-180")}
              aria-hidden="true"
            />
            {open ? "Hide explanation" : "Why this score?"}
          </button>
          <button
            type="button"
            onClick={() => void reevaluate()}
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-60"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", busy && "animate-spin")} aria-hidden="true" />
            {busy ? "Evaluating…" : "Re-evaluate"}
          </button>
          {job.apply_url && (
            <a
              href={job.apply_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
            >
              Apply <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
          )}
        </div>

        {error && (
          <p role="alert" className="mt-2 text-xs text-rose-700">
            {error}
          </p>
        )}
        {open && loading && <p className="mt-3 text-xs text-slate-500">Loading explanation…</p>}
        {open && detail && <DetailPanel detail={detail} />}
      </article>
    </Card>
  );
}
