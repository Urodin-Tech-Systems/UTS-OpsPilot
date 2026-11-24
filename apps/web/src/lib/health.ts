export type ReadinessResponse =
  | { status: "ready"; database: "available" }
  | { status: "not_ready"; database: "unavailable" }
  | { status: "unavailable"; reason: "api_unreachable" };

export type HealthState =
  | { kind: "loading" }
  | { kind: "ready" }
  | { kind: "not-ready" }
  | { kind: "unavailable" }
  | { kind: "unexpected" };

function isReadinessResponse(value: unknown): value is ReadinessResponse {
  if (typeof value !== "object" || value === null || !("status" in value) || !("database" in value)) {
    return false;
  }

  const response = value as Record<string, unknown>;
  return (
    (response.status === "ready" && response.database === "available") ||
    (response.status === "not_ready" && response.database === "unavailable") ||
    (response.status === "unavailable" && response.reason === "api_unreachable")
  );
}

export async function fetchReadiness(signal?: AbortSignal): Promise<HealthState> {
  try {
    const response = await fetch("/api/v1/health/ready", {
      cache: "no-store",
      signal,
    });

    const payload: unknown = await response.json();
    if (!isReadinessResponse(payload)) return { kind: "unexpected" };
    if (response.status === 200 && payload.status === "ready") return { kind: "ready" };
    if (response.status === 503 && payload.status === "not_ready") return { kind: "not-ready" };
    if (response.status === 503 && payload.status === "unavailable") return { kind: "unavailable" };
    return { kind: "unexpected" };
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    return { kind: "unavailable" };
  }
}
