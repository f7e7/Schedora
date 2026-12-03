import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchReadiness, refreshSettings } from "./health";

afterEach(() => vi.unstubAllGlobals());

describe("readiness", () => {
  it("preserves dependency details from a degraded response", async () => {
    const report = { status: "degraded", checks: { postgres: "down", redis: "up" } };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(report, { status: 503 })));
    await expect(fetchReadiness(new AbortController().signal)).resolves.toEqual(report);
  });

  it("rejects malformed or unexpected responses", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ status: "ready" })));
    await expect(fetchReadiness(new AbortController().signal)).rejects.toThrow();
  });
});

describe("refresh interval", () => {
  it.each([5, 15, 60])("accepts %s seconds", (seconds) => {
    expect(refreshSettings.safeParse({ seconds }).success).toBe(true);
  });

  it.each([4, 61, 7.5, NaN])("rejects %s seconds", (seconds) => {
    expect(refreshSettings.safeParse({ seconds }).success).toBe(false);
  });
});
