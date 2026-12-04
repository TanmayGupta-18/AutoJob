import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ProfilePage } from "../pages/ProfilePage";
import { ResumeStudioPage } from "../pages/ResumeStudioPage";
import { profileService } from "../services/profileService";
import type { MasterProfile, ResumeRecord } from "../types";

vi.mock("../services/profileService", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../services/profileService")>();
  return {
    ...actual,
    profileService: {
      ...actual.profileService,
      getProfile: vi.fn(),
      updateProfile: vi.fn(),
      updateSkills: vi.fn(),
      listResumes: vi.fn(),
      getResume: vi.fn(),
      uploadResume: vi.fn(),
      deleteResume: vi.fn(),
      confirmExtraction: vi.fn(),
      rejectExtraction: vi.fn(),
    },
  };
});

const emptyProfile: MasterProfile = {
  id: "profile-1",
  full_name: null,
  email: null,
  phone: null,
  headline: null,
  summary: null,
  location_city: null,
  location_state: null,
  country: "India",
  preferred_locations: [],
  work_authorization: null,
  notice_period_days: null,
  years_of_experience: null,
  current_ctc_inr: null,
  expected_ctc_inr: null,
  links: {},
  preferences: {},
  created_at: "2026-12-04T00:00:00Z",
  updated_at: "2026-12-04T00:00:00Z",
  field_provenance: {},
  skills: [],
  sections: {
    education: [], experience: [], projects: [], certifications: [], achievements: [],
  },
};

const pendingResume: ResumeRecord = {
  id: "resume-1",
  title: "resume.pdf",
  original_filename: "resume.pdf",
  mime_type: "application/pdf",
  size_bytes: 100,
  sha256: "abc",
  upload_status: "PENDING",
  target_role: null,
  created_at: "2026-12-04T00:00:00Z",
  updated_at: "2026-12-04T00:00:00Z",
  extraction: {
    id: "extraction-1",
    status: "PENDING",
    source_type: "RESUME",
    verification_status: "UNVERIFIED",
    original_text: "Alex Example\nalex@example.com",
    structured_data: {
      profile: { full_name: "Alex Example", email: "alex@example.com" },
      sections: { education: [], experience: [], skills: [], projects: [], certifications: [], achievements: [] },
    },
    conflicts: [{ key: "profile.email", section: "profile", field: "email", existing: "old@example.com", incoming: "alex@example.com" }],
    reviewed_sections: [],
    resolutions: {},
    parser_version: "deterministic-v1",
    error_message: null,
    created_at: "2026-12-04T00:00:00Z",
    reviewed_at: null,
  },
};

describe("Phase 2 profile and resume workflows", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(profileService.getProfile).mockResolvedValue(null);
    vi.mocked(profileService.updateProfile).mockResolvedValue(emptyProfile);
    vi.mocked(profileService.updateSkills).mockResolvedValue(emptyProfile);
    vi.mocked(profileService.listResumes).mockResolvedValue([]);
    vi.mocked(profileService.getResume).mockResolvedValue(pendingResume);
    vi.mocked(profileService.uploadResume).mockResolvedValue(pendingResume as never);
    vi.mocked(profileService.confirmExtraction).mockResolvedValue(emptyProfile);
    vi.mocked(profileService.rejectExtraction).mockResolvedValue();
    vi.mocked(profileService.deleteResume).mockResolvedValue();
  });

  it("saves manually edited profile fields through the service", async () => {
    render(<ProfilePage />);
    fireEvent.change(await screen.findByLabelText("Full name"), {
      target: { value: "Alex Example" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save profile" }));

    await waitFor(() => expect(profileService.updateProfile).toHaveBeenCalled());
    expect(profileService.updateProfile).toHaveBeenCalledWith(
      expect.objectContaining({ full_name: "Alex Example", country: "India" })
    );
  });

  it("uploads a selected resume and displays its pending extraction", async () => {
    vi.mocked(profileService.listResumes).mockResolvedValue([pendingResume]);
    const { container } = render(<ResumeStudioPage />);
    const input = await screen.findByLabelText("Choose a PDF or DOCX resume");
    const file = new File(["pdf bytes"], "resume.pdf", { type: "application/pdf" });
    fireEvent.change(input, { target: { files: [file] } });

    expect(await screen.findByText(/Resume uploaded and parsed/)).toBeInTheDocument();
    expect(profileService.uploadResume).toHaveBeenCalledWith(file, expect.any(Function));
    expect(screen.getByText("Alex Example")).toBeInTheDocument();
    expect(container.querySelector("input[type=file]")).toBeInTheDocument();
  });

  it("requires and submits explicit choices for resume conflicts", async () => {
    vi.mocked(profileService.listResumes).mockResolvedValue([pendingResume]);
    render(<ResumeStudioPage />);
    fireEvent.click(await screen.findByText("resume.pdf"));

    expect(await screen.findByText(/Conflict: profile · email/)).toBeInTheDocument();
    const confirmButton = screen.getByRole("button", { name: "Confirm selected information" });
    expect(confirmButton).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: /Use resume value/ }));
    expect(confirmButton).toBeEnabled();
    fireEvent.click(confirmButton);

    await waitFor(() => expect(profileService.confirmExtraction).toHaveBeenCalledWith(
      "extraction-1",
      expect.objectContaining({
        sections: expect.arrayContaining(["profile"]),
        resolutions: { "profile.email": "incoming" },
      })
    ));
  });

  it("rejects invalid file extensions before calling the upload API", async () => {
    render(<ResumeStudioPage />);
    const input = await screen.findByLabelText("Choose a PDF or DOCX resume");
    fireEvent.change(input, {
      target: { files: [new File(["bytes"], "resume.exe")] },
    });
    expect(await screen.findByText("Choose a PDF or DOCX file.")).toBeInTheDocument();
    expect(profileService.uploadResume).not.toHaveBeenCalled();
  });
});
