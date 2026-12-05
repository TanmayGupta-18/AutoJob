import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { healthService } from "../services";

vi.mock("../services/profileService", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../services/profileService")>();
  return {
    ...actual,
    profileService: {
      ...actual.profileService,
      getProfile: vi.fn().mockResolvedValue(null),
      listResumes: vi.fn().mockResolvedValue([]),
    },
  };
});

vi.mock("../services/jobService", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../services/jobService")>();
  return {
    ...actual,
    jobService: {
      ...actual.jobService,
      listJobs: vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, page_size: 30 }),
      getJob: vi.fn(),
      searchJobs: vi.fn(),
      importText: vi.fn(),
      importUrl: vi.fn(),
      importPdf: vi.fn(),
    },
  };
});

vi.mock("../services/matchingService", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../services/matchingService")>();
  return {
    ...actual,
    matchingService: {
      ...actual.matchingService,
      getRecommendations: vi
        .fn()
        .mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0, profile: { exists: false, skills_count: 0, evidence_items: 0 } }),
      getStatus: vi.fn().mockResolvedValue({
        ai: { groq_configured: true, openrouter_configured: false, embeddings_configured: true, embedding_model: "m", llm_available: true },
        profile: { exists: false, skills_count: 0, evidence_items: 0 },
      }),
    },
  };
});

vi.mock("../services", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../services")>();
  return {
    ...actual,
    healthService: {
      ...actual.healthService,
      getApiHealth: vi.fn(),
      getDatabaseHealth: vi.fn(),
      getVectorHealth: vi.fn(),
      getSystemHealth: vi.fn(),
    },
  };
});

describe("App navigation and initial pages", () => {
  beforeEach(() => {
    vi.mocked(healthService.getSystemHealth).mockResolvedValue({
      api: {
        status: "ok",
        service: "AI Job Assistant",
        version: "0.1.0",
        environment: "test",
      },
      database: {
        status: "ok",
        database: "postgresql",
        latency_ms: 2.1,
        server_version: "16.4",
        detail: "PostgreSQL connection is healthy.",
      },
      vector: {
        status: "ok",
        extension: "vector",
        extension_version: "0.8.0",
        detail: "pgvector extension is installed and accessible.",
      },
      checkedAt: "2026-12-04T00:00:00.000Z",
    });
  });

  it("renders Dashboard with live infrastructure health and navigates to all 7 pages", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(
      await screen.findByRole("heading", { name: "Dashboard" })
    ).toBeInTheDocument();
    expect(await screen.findByText("FastAPI Backend")).toBeInTheDocument();
    expect(screen.getByText("PostgreSQL")).toBeInTheDocument();
    expect(screen.getByText("pgvector Extension")).toBeInTheDocument();

    const routesToVerify: Array<{ navLabel: string; heading: string; emptyText: string }> = [
      {
        navLabel: "Job Marketplace",
        heading: "Job Marketplace",
        emptyText: "No jobs ingested yet",
      },
      {
        navLabel: "Recommendations",
        heading: "Recommendations",
        emptyText: "No recommendations generated yet",
      },
      {
        navLabel: "Skill Intelligence",
        heading: "Skill Intelligence",
        emptyText: "No market intelligence snapshots yet",
      },
      {
        navLabel: "Resume Studio",
        heading: "Resume Studio",
        emptyText: "No resumes uploaded",
      },
      {
        navLabel: "Application Tracker",
        heading: "Application Tracker",
        emptyText: "No applications tracked yet",
      },
      {
        navLabel: "My Profile",
        heading: "My Profile",
        emptyText: "Contact and preferences",
      },
    ];

    for (const route of routesToVerify) {
      fireEvent.click(screen.getByRole("link", { name: route.navLabel }));
      expect(
        await screen.findByRole("heading", { name: route.heading })
      ).toBeInTheDocument();
      expect(screen.getByText(route.emptyText)).toBeInTheDocument();
    }
  });

  it("redirects unknown paths back to Dashboard", async () => {
    render(
      <MemoryRouter initialEntries={["/non-existent-route"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(
      await screen.findByRole("heading", { name: "Dashboard" })
    ).toBeInTheDocument();
  });
});
