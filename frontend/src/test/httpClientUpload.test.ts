import { describe, expect, it, vi } from "vitest";
import { createHttpClient } from "../services/httpClient";

describe("httpClient FormData requests", () => {
  it("strips Content-Type when body is FormData so multipart boundary can be set", async () => {
    const client = createHttpClient("http://example.test/api/v1");
    const adapter = vi.fn(async (config) => {
      const headers = config.headers;
      let contentType: unknown;
      if (headers && typeof (headers as { get?: (k: string) => unknown }).get === "function") {
        contentType =
          (headers as { get: (k: string) => unknown }).get("Content-Type") ??
          (headers as { get: (k: string) => unknown }).get("content-type");
      } else {
        contentType = (headers as Record<string, unknown>)?.["Content-Type"];
      }
      expect(config.data).toBeInstanceOf(FormData);
      expect(contentType == null || contentType === false || contentType === "").toBe(true);
      return {
        data: { ok: true },
        status: 200,
        statusText: "OK",
        headers: {},
        config,
      };
    });
    client.defaults.adapter = adapter as never;

    const form = new FormData();
    form.append("file", new File(["%PDF"], "a.pdf", { type: "application/pdf" }));
    await client.post("/profile/resumes/upload", form);

    expect(adapter).toHaveBeenCalled();
  });
});
