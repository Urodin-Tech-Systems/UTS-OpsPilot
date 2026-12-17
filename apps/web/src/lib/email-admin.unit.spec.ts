import { expect, test } from "@playwright/test";

import {
  createEmailProvider,
  createScheduledReport,
  enableEmailProvider,
  fetchEmailAccess,
  listEmailOutbox,
  listScheduledReportExecutions,
  providerVerificationErrorMessage,
  runScheduledReportNow,
  testSendEmailProvider,
  updateScheduledReport,
} from "./email-admin";

const ORG = "c0000000-0000-4000-8000-000000000001";
const ID = "d0000000-0000-4000-8000-000000000002";

type Capture = { url: string; init?: RequestInit };

function stubFetch(body: unknown, capture: Capture) {
  const original = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    capture.url = String(input);
    capture.init = init;
    return new Response(JSON.stringify(body), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  }) as typeof fetch;
  return original;
}

function headersOf(init?: RequestInit): Record<string, string> {
  return (init?.headers ?? {}) as Record<string, string>;
}

test("email access helper uses the tenant email access route", async () => {
  const capture: Capture = { url: "" };
  const original = stubFetch({ permissions: ["email.read"] }, capture);
  try {
    await fetchEmailAccess(ORG);
  } finally {
    globalThis.fetch = original;
  }
  expect(capture.url).toBe(`/api/v1/organisations/${ORG}/email/access`);
});

test("createEmailProvider posts priority and CSRF header", async () => {
  const capture: Capture = { url: "" };
  const original = stubFetch({ id: ID }, capture);
  try {
    await createEmailProvider(
      ORG,
      {
        name: "Primary SMTP",
        type: "smtp",
        config: { host: "smtp.example.com", port: 587 },
        credentials: { username: "ops", password: "secret" },
        sender_address: "ops@example.com",
        priority: 10,
      },
      "csrf-token",
    );
  } finally {
    globalThis.fetch = original;
  }
  expect(capture.url).toBe(`/api/v1/organisations/${ORG}/email/providers`);
  expect(capture.init?.method).toBe("POST");
  expect(headersOf(capture.init)["X-CSRF-Token"]).toBe("csrf-token");
  expect(JSON.parse(String(capture.init?.body))).toMatchObject({
    name: "Primary SMTP",
    priority: 10,
  });
});

test("test send and enable hit documented provider routes", async () => {
  const capture: Capture = { url: "" };
  const original = stubFetch({ delivered: true }, capture);
  try {
    await testSendEmailProvider(ORG, ID, "ops@example.com", "csrf-token");
    expect(capture.url).toBe(
      `/api/v1/organisations/${ORG}/email/providers/${ID}/test-send`,
    );
    expect(JSON.parse(String(capture.init?.body))).toEqual({
      recipient_email: "ops@example.com",
    });
    await enableEmailProvider(ORG, ID, "csrf-token");
    expect(capture.url).toBe(
      `/api/v1/organisations/${ORG}/email/providers/${ID}/enable`,
    );
  } finally {
    globalThis.fetch = original;
  }
});

test("outbox filters map to API query parameters", async () => {
  const capture: Capture = { url: "" };
  const original = stubFetch(
    { items: [], total: 0, limit: 50, offset: 0 },
    capture,
  );
  try {
    await listEmailOutbox(ORG, {
      status: "failed",
      category: "scheduled_report",
      provider_id: ID,
      recipient: "ops@example.com",
      from: "2026-01-01T00:00:00.000Z",
      to: "2026-01-02T00:00:00.000Z",
    });
  } finally {
    globalThis.fetch = original;
  }
  expect(capture.url).toContain(`/api/v1/organisations/${ORG}/email/outbox?`);
  expect(capture.url).toContain("status=failed");
  expect(capture.url).toContain("category=scheduled_report");
  expect(capture.url).toContain(`provider_id=${ID}`);
  expect(capture.url).toContain("recipient=ops%40example.com");
  expect(capture.url).toContain("from=2026-01-01T00%3A00%3A00.000Z");
});

test("scheduled report helpers use documented routes and JSON bodies", async () => {
  const capture: Capture = { url: "" };
  const original = stubFetch({ id: ID, status: "queued" }, capture);
  try {
    await createScheduledReport(
      ORG,
      {
        name: "Daily operations",
        report_type: "operational_summary",
        schedule_cron: "0 8 * * *",
        schedule_timezone: "UTC",
        email_recipients: ["ops@example.com"],
        enabled: true,
      },
      "csrf-token",
    );
    expect(capture.url).toBe(`/api/v1/organisations/${ORG}/scheduled-reports`);
    expect(JSON.parse(String(capture.init?.body))).toMatchObject({
      schedule_cron: "0 8 * * *",
      report_type: "operational_summary",
    });
    await updateScheduledReport(ORG, ID, { enabled: false }, "csrf-token");
    expect(capture.url).toBe(
      `/api/v1/organisations/${ORG}/scheduled-reports/${ID}`,
    );
    expect(capture.init?.method).toBe("PATCH");
    await runScheduledReportNow(ORG, ID, "csrf-token");
    expect(capture.url).toBe(
      `/api/v1/organisations/${ORG}/scheduled-reports/${ID}/run`,
    );
    expect(capture.init?.method).toBe("POST");
    await listScheduledReportExecutions(ORG, { reportId: ID, limit: 10 });
    expect(capture.url).toContain(
      `/api/v1/organisations/${ORG}/scheduled-reports/executions?`,
    );
    expect(capture.url).toContain(`report_id=${ID}`);
    expect(capture.url).toContain("limit=10");
  } finally {
    globalThis.fetch = original;
  }
});


test("createEmailProvider accepts Brevo and Resend API-key provider types", async () => {
  const original = globalThis.fetch;
  try {
    for (const type of ["brevo", "resend"] as const) {
      const capture: Capture = { url: "" };
      const restore = stubFetch({ id: ID }, capture);
      try {
        await createEmailProvider(
          ORG,
          {
            name: `${type} provider`,
            type,
            config: { timeout_seconds: 30 },
            credentials: { api_key: "synthetic-test-key" },
            sender_address: "ops@example.com",
          },
          "csrf-token",
        );
      } finally {
        globalThis.fetch = restore;
      }
      expect(capture.url).toBe(`/api/v1/organisations/${ORG}/email/providers`);
      expect(JSON.parse(String(capture.init?.body))).toMatchObject({
        type,
        credentials: { api_key: "synthetic-test-key" },
      });
    }
  } finally {
    globalThis.fetch = original;
  }
});


test("provider verification errors explain sender-domain and identity requirements", () => {
  expect(providerVerificationErrorMessage("sender_domain_not_configured")).toContain(
    "Add this sender domain",
  );
  expect(providerVerificationErrorMessage("sender_domain_not_verified")).toContain(
    "SPF/DKIM authentication",
  );
  expect(providerVerificationErrorMessage("sender_not_verified")).toContain(
    "Verify this exact sender address",
  );
  expect(providerVerificationErrorMessage("unexpected_error")).toBe(
    "Provider verification failed (unexpected_error).",
  );
  expect(providerVerificationErrorMessage(null)).toBeNull();
});
