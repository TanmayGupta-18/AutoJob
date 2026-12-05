import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { RecommendationsPage } from "../pages/RecommendationsPage";
import { matchingService } from "../services/matchingService";
import type { MatchDetail, MatchSummary } from "../types";

vi.mock("../services/matchingService", () => ({
  matchingService: {
    getStatus: vi.fn(),
    getRecommendations: vi.fn(),
    getMatch: vi.fn(),
    evaluateJob: vi.fn(),
    evaluateBatch: vi.fn(),
  },
}));

const summary: MatchSummary = {
  job: {
    id: "job-1",
    title: "Backend Engineer",
    company_name: "Acme",
    location_city: "Pune",
    location_state: "Maharashtra",
    work_mode: "hybrid",
    apply_url: "https://example.com/apply",
    source: "adzuna",
    is_active: true,
  },
  overall_score: 72.4,
  label: "good",
  confidence: 0.6,
  summary: "Good match (72%). 2 of 4 skills matched.",
  skill_score: 70,
  semantic_score: 80,
  experience_score: 100,
  location_score: 100,
  counts: { matched: 2, partial: 0, missing: 1, unknown: 1 },
  top_actions: ["Close required skill gaps: Kafka"],
  is_stale: false,
  match_status: "suggested",
  computed_at: "2026-12-04T00:00:00Z",
};

const detail: MatchDetail = {
  ...summary,
  components: [
    { name: "skills", score: 70, weight: 0.45, effective_weight: 0.5, note: "2 matched" },
    { name: "semantic", score: null, weight: 0.2, effective_weight: 0, note: "Embeddings unavailable." },
  ],
  assessments: [
    {
      requirement: "Python",
      kind: "skill",
      importance: "required",
      verdict: "MATCHED",
      credit: 1,
      method: "exact",
      confidence: 1,
      reasoning: "Python is listed in your profile skills.",
      evidence: [{ source: "skill", label: "Python", snippet: "intermediate" }],
    },
    {
      requirement: "Terraform",
      kind: "skill",
      importance: "preferred",
      verdict: "UNKNOWN",
      credit: 0.35,
      method: "none",
      confidence: 0,
      reasoning: "No explicit evidence in your profile; not counted as a gap.",
      evidence: [],
    },
  ],
  actions: [
    {
      type: "add_evidence",
      priority: "medium",
      title: "Add evidence if you have it: Terraform",
      detail: "Your profile doesn't mention these.",
      skills: ["Terraform"],
    },
  ],
  warnings: [],
  meta: {},
};

const readyStatus = {
  ai: {
    groq_configured: true,
    openrouter_configured: true,
    embeddings_configured: true,
    embedding_model: "@cf/baai/bge-m3",
    llm_available: true,
  },
  profile: { exists: true, skills_count: 5, evidence_items: 3 },
};

function renderPage() {
  return render(
    <MemoryRouter>
      <RecommendationsPage />
    </MemoryRouter>
  );
}

describe("RecommendationsPage", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(matchingService.getStatus).mockResolvedValue(readyStatus);
  });

  it("shows the honest empty state when nothing has been evaluated", async () => {
    vi.mocked(matchingService.getRecommendations).mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
      profile: readyStatus.profile,
    });
    renderPage();
    expect(await screen.findByText("No recommendations generated yet")).toBeInTheDocument();
  });

  it("renders ranked matches with score, counts and expandable explanation", async () => {
    vi.mocked(matchingService.getRecommendations).mockResolvedValue({
      items: [summary],
      total: 1,
      limit: 50,
      offset: 0,
      profile: readyStatus.profile,
    });
    vi.mocked(matchingService.getMatch).mockResolvedValue(detail);
    renderPage();

    expect(await screen.findByText("Backend Engineer")).toBeInTheDocument();
    expect(screen.getByLabelText(/Match score 72 percent/)).toBeInTheDocument();
    expect(screen.getByText("1 unknown")).toBeInTheDocument();
    expect(screen.getByText("Close required skill gaps: Kafka")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Why this score/ }));
    expect(await screen.findByText("Score breakdown")).toBeInTheDocument();
    expect(screen.getByText("Python is listed in your profile skills.")).toBeInTheDocument();
    expect(
      screen.getByText("No explicit evidence in your profile; not counted as a gap.")
    ).toBeInTheDocument();
    expect(screen.getByText("Add evidence if you have it: Terraform")).toBeInTheDocument();
    expect(matchingService.getMatch).toHaveBeenCalledWith("job-1");
  });

  it("evaluates in batches until none remain, then reloads", async () => {
    vi.mocked(matchingService.getRecommendations).mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
      profile: readyStatus.profile,
    });
    vi.mocked(matchingService.evaluateBatch)
      .mockResolvedValueOnce({ evaluated: 5, failed: [], remaining: 2, results: [] })
      .mockResolvedValueOnce({ evaluated: 2, failed: [], remaining: 0, results: [] });
    renderPage();
    await screen.findByText("No recommendations generated yet");

    fireEvent.click(screen.getByRole("button", { name: /Find matches/ }));
    await waitFor(() => expect(matchingService.evaluateBatch).toHaveBeenCalledTimes(2));
    expect(await screen.findByText(/Evaluated 7 jobs/)).toBeInTheDocument();
    expect(matchingService.getRecommendations).toHaveBeenCalledTimes(2);
  });

  it("warns about reduced accuracy mode when providers are not configured", async () => {
    vi.mocked(matchingService.getStatus).mockResolvedValue({
      ...readyStatus,
      ai: { ...readyStatus.ai, llm_available: false, embeddings_configured: false },
    });
    vi.mocked(matchingService.getRecommendations).mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
      profile: readyStatus.profile,
    });
    renderPage();
    expect(await screen.findByText(/Reduced accuracy mode/)).toBeInTheDocument();
  });

  it("shows an error state with retry when the API fails", async () => {
    vi.mocked(matchingService.getRecommendations).mockRejectedValue(new Error("boom"));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("boom");
  });
});
