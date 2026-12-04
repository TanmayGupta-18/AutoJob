import type { AxiosInstance } from "axios";
import { httpClient } from "./httpClient";

export interface JobListItem {
  id: string;
  source: string;
  external_job_id: string;
  title: string;
  company_name: string;
  location_city?: string | null;
  location_state?: string | null;
  country: string;
  work_mode?: string | null;
  employment_type?: string | null;
  salary_min_inr?: number | null;
  salary_max_inr?: number | null;
  salary_raw?: string | null;
  apply_url?: string | null;
  status: string;
  is_active: boolean;
  posted_at?: string | null;
  last_seen_at?: string | null;
  company_name_is_heuristic?: boolean;
  title_is_heuristic?: boolean;
  also_seen_sources?: unknown[];
}

export interface JobDetail extends JobListItem {
  description_text: string;
  raw_payload?: Record<string, unknown>;
  content_fingerprint?: string | null;
}

export interface JobListResponse {
  items: JobListItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface JobSearchResponse {
  items: JobDetail[];
  sources_queried: string[];
  sources_skipped: string[];
  errors: Array<{ source: string; error: string }>;
  persisted: number;
}

export interface JDImportResult {
  company_name?: string | null;
  role_title?: string | null;
  description_text: string;
  source_url?: string | null;
  apply_url?: string | null;
  extraction_notes: string[];
  job?: JobDetail | null;
}

export function createJobService(client: AxiosInstance = httpClient) {
  return {
    async listJobs(params: {
      q?: string;
      location?: string;
      source?: string;
      active_only?: boolean;
      page?: number;
      page_size?: number;
      sort?: "newest" | "oldest" | "company" | "title";
    } = {}): Promise<JobListResponse> {
      const response = await client.get<JobListResponse>("/jobs", { params });
      return response.data;
    },

    async getJob(id: string): Promise<JobDetail> {
      const response = await client.get<JobDetail>(`/jobs/${id}`);
      return response.data;
    },

    async searchJobs(input: {
      query?: string;
      location?: string;
      sources?: string[];
      page?: number;
      results_per_page?: number;
      persist?: boolean;
    }): Promise<JobSearchResponse> {
      const response = await client.post<JobSearchResponse>("/jobs/search", input);
      return response.data;
    },

    async refreshJobs(input: {
      query?: string;
      location?: string;
      sources?: string[];
      results_per_page?: number;
    }): Promise<{ upserted: number; expired: number; sources_queried: string[] }> {
      const response = await client.post("/jobs/refresh", input);
      return response.data;
    },

    async importText(text: string): Promise<JDImportResult> {
      const response = await client.post<JDImportResult>("/jobs/import/text", { text });
      return response.data;
    },

    async importUrl(url: string): Promise<JDImportResult> {
      const response = await client.post<JDImportResult>("/jobs/import/url", { url });
      return response.data;
    },

    async importPdf(file: File): Promise<JDImportResult> {
      const data = new FormData();
      data.append("file", file);
      const response = await client.post<JDImportResult>("/jobs/import/pdf", data, {
        headers: { "Content-Type": undefined as unknown as string },
      });
      return response.data;
    },
  };
}

export const jobService = createJobService();
