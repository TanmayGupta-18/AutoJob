import type { AxiosInstance } from "axios";
import type {
  ItemSection,
  MasterProfile,
  ProfileSection,
  ResumeConflict,
  ResumeRecord,
  ResumeUploadResult,
  UploadProgress,
} from "../types";
import { httpClient } from "./httpClient";

export interface ProfileUpdateInput {
  full_name?: string | null;
  email?: string | null;
  phone?: string | null;
  headline?: string | null;
  summary?: string | null;
  location_city?: string | null;
  location_state?: string | null;
  country?: string;
  preferred_locations?: string[];
  work_authorization?: string | null;
  notice_period_days?: number | null;
  years_of_experience?: number | null;
  current_ctc_inr?: number | null;
  expected_ctc_inr?: number | null;
  links?: Record<string, string>;
  preferences?: Record<string, unknown>;
  [section: string]: unknown;
}

export interface SkillInput {
  name: string;
  proficiency_level: string;
  years_experience: number | null;
  is_primary: boolean;
}

export interface ConfirmExtractionInput {
  sections: ProfileSection[];
  resolutions: Record<string, unknown>;
}

export function createProfileService(client: AxiosInstance = httpClient) {
  return {
    async getProfile(): Promise<MasterProfile | null> {
      const response = await client.get<MasterProfile | null>("/profile");
      return response.data;
    },
    async updateProfile(input: ProfileUpdateInput): Promise<MasterProfile> {
      const response = await client.put<MasterProfile>("/profile", input);
      return response.data;
    },
    async updateSkills(skills: SkillInput[]): Promise<MasterProfile> {
      const response = await client.put<MasterProfile>("/profile/skills", { skills });
      return response.data;
    },
    async listResumes(): Promise<ResumeRecord[]> {
      const response = await client.get<{ resumes: ResumeRecord[] }>("/profile/resumes");
      return response.data.resumes;
    },
    async getResume(id: string): Promise<ResumeRecord> {
      const response = await client.get<ResumeRecord>(`/profile/resumes/${id}`);
      return response.data;
    },
    async uploadResume(
      file: File,
      onProgress?: (progress: UploadProgress) => void
    ): Promise<ResumeUploadResult["resume"]> {
      const data = new FormData();
      data.append("file", file);
      const response = await client.post<ResumeUploadResult>("/profile/resumes/upload", data, {
        // Let the browser set multipart/form-data; Content-Type with boundary.
        headers: { "Content-Type": undefined as unknown as string },
        onUploadProgress: (event) =>
          onProgress?.({ loaded: event.loaded, total: event.total }),
      });
      return response.data.resume;
    },
    async deleteResume(id: string): Promise<void> {
      await client.delete(`/profile/resumes/${id}`);
    },
    async getConflicts(): Promise<ResumeConflict[]> {
      const response = await client.get<{ conflicts: ResumeConflict[] }>("/profile/conflicts");
      return response.data.conflicts;
    },
    async confirmExtraction(
      id: string,
      input: ConfirmExtractionInput
    ): Promise<MasterProfile> {
      const response = await client.post<{ status: string; profile: MasterProfile }>(
        `/profile/extractions/${id}/confirm`,
        input
      );
      return response.data.profile;
    },
    async rejectExtraction(id: string): Promise<void> {
      await client.post(`/profile/extractions/${id}/reject`);
    },
  };
}

export const profileService = createProfileService();

export const PROFILE_SECTIONS: ItemSection[] = [
  "education",
  "experience",
  "projects",
  "certifications",
  "achievements",
];
