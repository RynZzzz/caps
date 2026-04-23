import { describe, it, expect } from "vitest";
import { fetchAiSummary } from "./aiSummary";

describe("fetchAiSummary", () => {
  it("returns result when api has getAiSummary", async () => {
    const api = {
      getAiSummary: async (sessionId) => ({
        success: true,
        session_id: sessionId,
        summary: "ok",
        config: {},
      }),
    };
    const result = await fetchAiSummary(api, "session-1");
    expect(result.summary).toBe("ok");
  });

  it("throws when api missing getAiSummary", async () => {
    await expect(fetchAiSummary({}, "session-1")).rejects.toThrow(
      "AI summary service unavailable",
    );
  });
});
