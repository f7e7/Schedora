import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchServiceState } from "./health";

afterEach(() => vi.unstubAllGlobals());

describe("foundation readiness", () => {
  it.each([
    [200, { status: "ready" }, "ready"],
    [503, { status: "degraded" }, "degraded"],
    [200, { status: "degraded" }, "unavailable"],
    [200, null, "unavailable"],
    [404, { status: "ready" }, "unavailable"],
  ])("maps HTTP %s and readiness body", async (status, data, expected) => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(Response.json(data, { status })),
    );
    expect(await fetchServiceState()).toBe(expected);
  });
});
