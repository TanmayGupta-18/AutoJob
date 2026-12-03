import { AxiosError, AxiosHeaders, type AxiosAdapter, type InternalAxiosRequestConfig } from "axios";
import { describe, expect, it } from "vitest";
import { ApiClientError, createHealthService, createHttpClient } from "../services";

function createMockClient(adapter: AxiosAdapter) {
  const client = createHttpClient("http://localhost:8000/api/v1");
  client.defaults.adapter = adapter;
  return client;
}

describe("API service layer", () => {
  it("handles successful health responses", async () => {
    const mockClient = createMockClient(async (config: InternalAxiosRequestConfig) => {
      if (config.url === "/health") {
        return {
          data: {
            status: "ok",
            service: "AI Job Assistant",
            version: "0.1.0",
            environment: "development",
          },
          status: 200,
          statusText: "OK",
          headers: {},
          config,
        };
      }
      if (config.url === "/health/database") {
        return {
          data: {
            status: "ok",
            database: "postgresql",
            latency_ms: 1.5,
            server_version: "16.4",
            detail: "PostgreSQL connection is healthy.",
          },
          status: 200,
          statusText: "OK",
          headers: {},
          config,
        };
      }
      return {
        data: {
          status: "ok",
          extension: "vector",
          extension_version: "0.8.0",
          detail: "pgvector extension is installed and accessible.",
        },
        status: 200,
        statusText: "OK",
        headers: {},
        config,
      };
    });

    const service = createHealthService(mockClient);
    const snapshot = await service.getSystemHealth();

    expect(snapshot.api?.status).toBe("ok");
    expect(snapshot.database?.status).toBe("ok");
    expect(snapshot.vector?.extension_version).toBe("0.8.0");
  });

  it("normalizes structured backend error envelopes", async () => {
    const mockClient = createMockClient(async (config: InternalAxiosRequestConfig) => {
      throw new AxiosError(
        "Service Unavailable",
        "ERR_BAD_RESPONSE",
        config,
        undefined,
        {
          data: {
            error: {
              code: "service_unavailable",
              message: "PostgreSQL is unreachable.",
            },
          },
          status: 503,
          statusText: "Service Unavailable",
          headers: new AxiosHeaders(),
          config,
        }
      );
    });

    const service = createHealthService(mockClient);
    await expect(service.getApiHealth()).rejects.toMatchObject({
      name: "ApiClientError",
      statusCode: 503,
      code: "service_unavailable",
      message: "PostgreSQL is unreachable.",
    });
  });

  it("handles network errors gracefully in getSystemHealth", async () => {
    const mockClient = createMockClient(async (config: InternalAxiosRequestConfig) => {
      throw new AxiosError("Network Error", "ERR_NETWORK", config);
    });

    const service = createHealthService(mockClient);

    await expect(service.getApiHealth()).rejects.toBeInstanceOf(ApiClientError);
    await expect(service.getApiHealth()).rejects.toMatchObject({
      code: "network_error",
      statusCode: null,
    });

    const snapshot = await service.getSystemHealth();
    expect(snapshot.api).toBeNull();
    expect(snapshot.database).toBeNull();
    expect(snapshot.vector).toBeNull();
  });
});
