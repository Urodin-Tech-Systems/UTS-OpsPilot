import { expect, test } from "@playwright/test";

import { HEALTH_LABELS, healthClass, healthLabel, listServices } from "./inventory";

const ORG = "c0000000-0000-4000-8000-000000000001";

test("health labels distinguish every monitoring state", () => {
  expect(healthLabel("healthy")).toBe("Healthy");
  expect(healthLabel("degraded")).toBe("Degraded");
  expect(healthLabel("unavailable")).toBe("Unavailable");
  expect(healthLabel("unknown")).toBe("Not monitored");
  expect(healthLabel("stale")).toBe("Stale");
  expect(new Set(Object.values(HEALTH_LABELS)).size).toBe(5);
  expect(healthClass("unknown")).not.toBe(healthClass("healthy"));
  expect(healthClass("stale")).not.toBe(healthClass("healthy"));
});

test("listServices sends search, environment and pagination", async () => {
  const originalFetch = globalThis.fetch;
  let requestedUrl = "";
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    requestedUrl = String(input);
    return new Response(
      JSON.stringify({ items: [], total: 0, limit: 20, offset: 40 }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  }) as typeof fetch;
  try {
    await listServices(ORG, {
      search: "  payments  ",
      environment: "production",
      status: "active",
      limit: 20,
      offset: 40,
    });
    const url = new URL(requestedUrl, "http://localhost:3000");
    expect(url.pathname).toContain(`/organisations/${ORG}/services`);
    expect(url.searchParams.get("search")).toBe("payments");
    expect(url.searchParams.get("environment")).toBe("production");
    expect(url.searchParams.get("status")).toBe("active");
    expect(url.searchParams.get("offset")).toBe("40");
  } finally {
    globalThis.fetch = originalFetch;
  }
});
