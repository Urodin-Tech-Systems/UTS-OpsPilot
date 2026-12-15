import { expect, test } from "@playwright/test";

import {
  INCIDENT_SEVERITY_LABELS,
  INCIDENT_STATUS_LABELS,
  incidentSeverityClass,
  incidentStatusClass,
  incidentStatusLabel,
  listIncidents,
} from "./inventory";

const ORG = "c0000000-0000-4000-8000-000000000001";

test("incident status and severity labels are distinct and classed", () => {
  expect(incidentStatusLabel("open")).toBe("Open");
  expect(incidentStatusLabel("investigating")).toBe("Investigating");
  expect(incidentStatusLabel("resolved")).toBe("Resolved");
  expect(new Set(Object.values(INCIDENT_STATUS_LABELS)).size).toBe(5);
  expect(new Set(Object.values(INCIDENT_SEVERITY_LABELS)).size).toBe(4);
  expect(incidentStatusClass("resolved")).not.toBe(incidentStatusClass("open"));
  expect(incidentSeverityClass("critical")).not.toBe(incidentSeverityClass("low"));
});

test("listIncidents sends filters, search and pagination", async () => {
  const originalFetch = globalThis.fetch;
  let requestedUrl = "";
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    requestedUrl = String(input);
    return new Response(
      JSON.stringify({
        items: [],
        total: 0,
        active_total: 0,
        high_total: 0,
        unassigned_total: 0,
        limit: 20,
        offset: 40,
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  }) as typeof fetch;
  try {
    await listIncidents(ORG, {
      status: "open",
      severity: "critical",
      unassigned: true,
      search: "  INC-000001  ",
      limit: 20,
      offset: 40,
    });
    const url = new URL(requestedUrl, "http://localhost:3000");
    expect(url.pathname).toContain(`/organisations/${ORG}/incidents`);
    expect(url.searchParams.get("status")).toBe("open");
    expect(url.searchParams.get("severity")).toBe("critical");
    expect(url.searchParams.get("unassigned")).toBe("true");
    expect(url.searchParams.get("search")).toBe("INC-000001");
    expect(url.searchParams.get("offset")).toBe("40");
  } finally {
    globalThis.fetch = originalFetch;
  }
});
