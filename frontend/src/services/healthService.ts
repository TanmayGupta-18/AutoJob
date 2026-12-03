import type { AxiosInstance } from "axios";
import type {
  DatabaseHealthResponse,
  HealthResponse,
  SystemHealthSnapshot,
  VectorHealthResponse,
} from "../types";
import { httpClient } from "./httpClient";

export function createHealthService(client: AxiosInstance = httpClient) {
  return {
    async getApiHealth(): Promise<HealthResponse> {
      const response = await client.get<HealthResponse>("/health");
      return response.data;
    },

    async getDatabaseHealth(): Promise<DatabaseHealthResponse> {
      const response = await client.get<DatabaseHealthResponse>("/health/database");
      return response.data;
    },

    async getVectorHealth(): Promise<VectorHealthResponse> {
      const response = await client.get<VectorHealthResponse>("/health/vector");
      return response.data;
    },

    async getSystemHealth(): Promise<SystemHealthSnapshot> {
      const [apiResult, dbResult, vectorResult] = await Promise.allSettled([
        this.getApiHealth(),
        this.getDatabaseHealth(),
        this.getVectorHealth(),
      ]);

      return {
        api: apiResult.status === "fulfilled" ? apiResult.value : null,
        database: dbResult.status === "fulfilled" ? dbResult.value : null,
        vector: vectorResult.status === "fulfilled" ? vectorResult.value : null,
        checkedAt: new Date().toISOString(),
      };
    },
  };
}

export const healthService = createHealthService();
