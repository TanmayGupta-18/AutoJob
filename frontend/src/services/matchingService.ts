import type { AxiosInstance } from "axios";
import type {
  BatchEvaluateResponse,
  MatchDetail,
  MatchingStatus,
  RecommendationsResponse,
} from "../types";
import { httpClient } from "./httpClient";

// LLM + embedding calls can take much longer than the default 10s API timeout.
const EVALUATE_TIMEOUT_MS = 180_000;

export function createMatchingService(client: AxiosInstance = httpClient) {
  return {
    async getStatus(): Promise<MatchingStatus> {
      const response = await client.get<MatchingStatus>("/matching/status");
      return response.data;
    },

    async getRecommendations(
      params: { min_score?: number; limit?: number; offset?: number } = {}
    ): Promise<RecommendationsResponse> {
      const response = await client.get<RecommendationsResponse>("/matching/recommendations", {
        params,
      });
      return response.data;
    },

    async getMatch(jobId: string): Promise<MatchDetail> {
      const response = await client.get<MatchDetail>(`/matching/jobs/${jobId}`);
      return response.data;
    },

    async evaluateJob(jobId: string, force = false): Promise<MatchDetail> {
      const response = await client.post<MatchDetail>(
        `/matching/jobs/${jobId}/evaluate`,
        { force },
        { timeout: EVALUATE_TIMEOUT_MS }
      );
      return response.data;
    },

    async evaluateBatch(
      input: { limit?: number; force?: boolean; job_ids?: string[] } = {}
    ): Promise<BatchEvaluateResponse> {
      const response = await client.post<BatchEvaluateResponse>(
        "/matching/evaluate",
        { limit: 5, force: false, ...input },
        { timeout: EVALUATE_TIMEOUT_MS }
      );
      return response.data;
    },
  };
}

export const matchingService = createMatchingService();
