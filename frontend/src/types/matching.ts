export type MatchVerdict = "MATCHED" | "PARTIAL" | "MISSING" | "UNKNOWN";
export type MatchLabel = "strong" | "good" | "fair" | "low";

export interface MatchJob {
  id: string;
  title: string;
  company_name: string;
  location_city?: string | null;
  location_state?: string | null;
  work_mode?: string | null;
  employment_type?: string | null;
  salary_raw?: string | null;
  apply_url?: string | null;
  source: string;
  posted_at?: string | null;
  is_active: boolean;
}

export interface VerdictCounts {
  matched: number;
  partial: number;
  missing: number;
  unknown: number;
}

export interface MatchSummary {
  job: MatchJob;
  overall_score: number;
  label: MatchLabel;
  confidence: number;
  summary: string;
  skill_score: number | null;
  semantic_score: number | null;
  experience_score: number | null;
  location_score: number | null;
  counts: VerdictCounts;
  top_actions: string[];
  is_stale: boolean;
  match_status: string;
  computed_at: string;
}

export interface MatchEvidence {
  source: string;
  label: string;
  snippet: string;
  similarity?: number | null;
}

export interface MatchAssessment {
  requirement: string;
  kind: "skill" | "qualification";
  importance: "required" | "preferred";
  verdict: MatchVerdict;
  credit: number;
  method: string;
  confidence: number;
  reasoning: string;
  evidence: MatchEvidence[];
}

export interface MatchComponent {
  name: string;
  score: number | null;
  weight: number;
  effective_weight: number;
  note: string;
}

export interface MatchAction {
  type: string;
  priority: "high" | "medium" | "low";
  title: string;
  detail: string;
  skills: string[];
}

export interface MatchDetail extends MatchSummary {
  components: MatchComponent[];
  assessments: MatchAssessment[];
  actions: MatchAction[];
  warnings: string[];
  meta: Record<string, unknown>;
}

export interface ProfileReadiness {
  exists: boolean;
  skills_count: number;
  evidence_items: number;
}

export interface AIStatus {
  groq_configured: boolean;
  openrouter_configured: boolean;
  embeddings_configured: boolean;
  embedding_model?: string | null;
  llm_available: boolean;
}

export interface MatchingStatus {
  ai: AIStatus;
  profile: ProfileReadiness;
}

export interface RecommendationsResponse {
  items: MatchSummary[];
  total: number;
  limit: number;
  offset: number;
  profile: ProfileReadiness;
}

export interface BatchEvaluateResponse {
  evaluated: number;
  failed: Array<{ job_id: string; error: string }>;
  remaining: number;
  results: MatchSummary[];
}
