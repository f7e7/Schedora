export type ServiceState = "checking" | "ready" | "degraded" | "unavailable";

export async function fetchServiceState(
  signal?: AbortSignal,
): Promise<ServiceState> {
  const response = await fetch("/api/v1/health/ready", { signal });
  if (response.status !== 200 && response.status !== 503) return "unavailable";
  const data: unknown = await response.json();
  if (typeof data !== "object" || data === null || !("status" in data)) {
    return "unavailable";
  }
  if (response.ok && data.status === "ready") return "ready";
  if (response.status === 503 && data.status === "degraded") return "degraded";
  return "unavailable";
}
