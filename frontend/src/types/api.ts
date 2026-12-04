export type HealthCheckStatus = "ok" | "error";

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
  environment: string;
}

export interface DatabaseHealthResponse {
  status: HealthCheckStatus;
  database: string;
  latency_ms: number | null;
  server_version: string | null;
  detail: string;
}

export interface VectorHealthResponse {
  status: HealthCheckStatus;
  extension: string;
  extension_version: string | null;
  detail: string;
}

export interface SystemHealthSnapshot {
  api: HealthResponse | null;
  database: DatabaseHealthResponse | null;
  vector: VectorHealthResponse | null;
  checkedAt: string;
}

export interface ApiErrorDetail {
  code: string;
  message: string;
  details?: unknown;
}

export interface ApiErrorEnvelope {
  error: ApiErrorDetail;
}
