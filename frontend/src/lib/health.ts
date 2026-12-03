import { z } from "zod";

export const refreshSettings = z.object({
  seconds: z
    .number()
    .int()
    .min(5, "Enter at least 5 seconds.")
    .max(60, "Enter at most 60 seconds."),
});

const dependencyState = z.enum(["up", "down"]);
const readiness = z.object({
  status: z.enum(["ready", "degraded"]),
  checks: z.object({ postgres: dependencyState, redis: dependencyState }),
});

export async function fetchReadiness(signal: AbortSignal) {
  const response = await fetch("/api/v1/health/ready", { signal, cache: "no-store" });
  if (response.status !== 200 && response.status !== 503) {
    throw new Error("The health endpoint did not return a readiness report.");
  }
  return readiness.parse(await response.json());
}
