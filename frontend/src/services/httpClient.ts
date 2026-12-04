import axios, { AxiosError, type AxiosInstance } from "axios";
import type { ApiErrorEnvelope } from "../types";

export class ApiClientError extends Error {
  public readonly statusCode: number | null;
  public readonly code: string;
  public readonly details?: unknown;

  constructor(
    message: string,
    options: { statusCode?: number | null; code?: string; details?: unknown } = {}
  ) {
    super(message);
    this.name = "ApiClientError";
    this.statusCode = options.statusCode ?? null;
    this.code = options.code ?? "api_error";
    this.details = options.details;
  }
}

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL?.trim() || "http://localhost:8000/api/v1";

export function normalizeApiError(error: unknown): ApiClientError {
  if (error instanceof ApiClientError) {
    return error;
  }

  if (axios.isAxiosError(error)) {
    const axiosErr = error as AxiosError<ApiErrorEnvelope | { detail?: string }>;
    const statusCode = axiosErr.response?.status ?? null;
    const responseData = axiosErr.response?.data;

    if (responseData && typeof responseData === "object") {
      if ("error" in responseData && responseData.error) {
        return new ApiClientError(responseData.error.message, {
          statusCode,
          code: responseData.error.code,
          details: responseData.error.details,
        });
      }
      if ("detail" in responseData && typeof responseData.detail === "string") {
        return new ApiClientError(responseData.detail, {
          statusCode,
          code: "http_error",
        });
      }
    }

    if (axiosErr.code === "ECONNABORTED") {
      return new ApiClientError("Request timed out while contacting the backend.", {
        statusCode,
        code: "timeout",
      });
    }

    if (!axiosErr.response) {
      return new ApiClientError(
        "Unable to reach the backend API. Verify the FastAPI server is running.",
        {
          statusCode: null,
          code: "network_error",
        }
      );
    }

    return new ApiClientError(axiosErr.message || "Request failed.", {
      statusCode,
      code: "http_error",
    });
  }

  if (error instanceof Error) {
    return new ApiClientError(error.message, { code: "unexpected_error" });
  }

  return new ApiClientError("An unknown error occurred.", { code: "unknown_error" });
}

export function createHttpClient(baseURL: string = API_BASE_URL): AxiosInstance {
  const client = axios.create({
    baseURL,
    timeout: 10000,
    headers: {
      // Do not set Content-Type globally. Axios sets application/json for
      // plain-object bodies; the browser must set multipart boundaries for FormData.
      Accept: "application/json",
    },
  });

    client.interceptors.request.use((config) => {
    if (typeof FormData !== "undefined" && config.data instanceof FormData) {
      const headers = config.headers as {
        set?: (key: string, value: unknown) => void;
        delete?: (key: string) => void;
      } & Record<string, unknown>;

      if (typeof headers.set === "function") {
        headers.set("Content-Type", false);
      } else {
        delete headers["Content-Type"];
        delete headers["content-type"];
      }
    }

    return config;
  });

  client.interceptors.response.use(
    (response) => response,
    (error) => Promise.reject(normalizeApiError(error))
  );

  return client;
}

export const httpClient = createHttpClient();
