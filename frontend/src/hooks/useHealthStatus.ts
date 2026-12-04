import { useCallback, useEffect, useState } from "react";
import { ApiClientError, healthService } from "../services";
import type { SystemHealthSnapshot } from "../types";

export interface UseHealthStatusResult {
  data: SystemHealthSnapshot | null;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
}

export function useHealthStatus(): UseHealthStatusResult {
  const [data, setData] = useState<SystemHealthSnapshot | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const snapshot = await healthService.getSystemHealth();
      setData(snapshot);
      if (!snapshot.api && !snapshot.database && !snapshot.vector) {
        setError("Backend health endpoints are unreachable.");
      }
    } catch (err) {
      const message =
        err instanceof ApiClientError
          ? err.message
          : "Failed to query backend health status.";
      setError(message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { data, loading, error, refresh };
}
