import { expect, test } from "@playwright/test";

import {
  downloadIncidentsReportCsv,
  fetchReportSummary,
  listNotifications,
  notificationEventLabel,
  reportQuery,
} from "./inventory";

const ORG = "c0000000-0000-4000-8000-000000000001";

function stubFetch(body: unknown, capture: { url: string }) {
  const original = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    capture.url = String(input);
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  }) as typeof fetch;
  return original;
}

test("notification event labels cover lifecycle events", () => {
  expect(notificationEventLabel("incident_created")).toBe("Incident created");
  expect(notificationEventLabel("severity_escalated")).toBe("Severity escalated");
  expect(notificationEventLabel("health_changed")).toBe("Service health changed");
  expect(notificationEventLabel("unknown_event")).toBe("unknown_event");
});

test("listNotifications sends unread/category/pagination filters", async () => {
  const capture = { url: "" };
  const original = stubFetch({ items: [], total: 0, unread_total: 0, limit: 20, offset: 0 }, capture);
  try {
    await listNotifications(ORG, { unreadOnly: true, category: "health", limit: 20, offset: 40 });
  } finally {
    globalThis.fetch = original;
  }
  expect(capture.url).toContain(`/organisations/${ORG}/notifications?`);
  expect(capture.url).toContain("unread_only=true");
  expect(capture.url).toContain("category=health");
  expect(capture.url).toContain("offset=40");
});

test("reportQuery maps filters to validated query names", () => {
  const query = reportQuery({
    from: "2026-01-01T00:00:00.000Z",
    to: "2026-02-01T00:00:00.000Z",
    serviceId: "svc-1",
    severity: "critical",
    status: "open",
    siteId: "site-1",
  });
  expect(query.get("from")).toBe("2026-01-01T00:00:00.000Z");
  expect(query.get("service_id")).toBe("svc-1");
  expect(query.get("severity")).toBe("critical");
  expect(query.get("site_id")).toBe("site-1");
  expect(reportQuery({}).toString()).toBe("");
});

test("fetchReportSummary and CSV download hit summary/export routes", async () => {
  const capture = { url: "" };
  const original = stubFetch({}, capture);
  try {
    await fetchReportSummary(ORG, { severity: "high" });
    expect(capture.url).toContain(`/organisations/${ORG}/reports/summary?severity=high`);
    globalThis.fetch = (async (input: RequestInfo | URL) => {
      capture.url = String(input);
      return new Response("reference,title\r\nINC-1,x", {
        status: 200,
        headers: { "Content-Type": "text/csv" },
      });
    }) as typeof fetch;
    const blob = await downloadIncidentsReportCsv(ORG, { status: "open" });
    expect(capture.url).toContain(`/organisations/${ORG}/reports/incidents.csv?status=open`);
    expect(await blob.text()).toContain("INC-1");
  } finally {
    globalThis.fetch = original;
  }
});
