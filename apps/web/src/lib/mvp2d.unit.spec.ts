import { expect, test } from "@playwright/test";

import {
  createAutomationRule,
  createIntegration,
  listIntegrations,
  listInboundDeliveries,
  listOutboundDeliveries,
  retryOutboundDelivery,
} from "./inventory";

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

test("listIntegrations sends search/status/type filters with API parameter names", async () => {
  const capture: Capture = { url: "" };
  const original = stubFetch(
    { items: [], total: 0, limit: 50, offset: 0 },
    capture,
  );
  try {
    await listIntegrations(ORG, {
      search: "hook",
      status: "enabled",
      type: "outbound_webhook",
    });
  } finally {
    globalThis.fetch = original;
  }
  expect(capture.url).toContain(`/organisations/${ORG}/integrations?`);
  expect(capture.url).toContain("search=hook");
  expect(capture.url).toContain("status_filter=enabled");
  expect(capture.url).toContain("type_filter=outbound_webhook");
});

test("createIntegration posts JSON with CSRF header", async () => {
  const capture: Capture = { url: "" };
  const original = stubFetch({ id: ID, secret: "opspilot_int_once" }, capture);
  try {
    const created = await createIntegration(
      ORG,
      { name: "Inbound", type: "inbound_webhook" },
      "csrf-token",
    );
    expect(created.secret).toBe("opspilot_int_once");
  } finally {
    globalThis.fetch = original;
  }
  expect(capture.init?.method).toBe("POST");
  expect(headersOf(capture.init)["X-CSRF-Token"]).toBe("csrf-token");
  expect(JSON.parse(String(capture.init?.body))).toMatchObject({
    name: "Inbound",
    type: "inbound_webhook",
  });
});

test("delivery list helpers and retry hit the documented routes", async () => {
  const capture: Capture = { url: "" };
  const original = stubFetch({ items: [], total: 0 }, capture);
  try {
    await listInboundDeliveries(ORG, { integrationId: ID });
    expect(capture.url).toContain(`/integrations/deliveries/inbound?`);
    expect(capture.url).toContain(`integration_id=${ID}`);
    await listOutboundDeliveries(ORG, { status: "failed" });
    expect(capture.url).toContain(`/integrations/deliveries/outbound?`);
    expect(capture.url).toContain("status_filter=failed");
    await retryOutboundDelivery(ORG, ID, "csrf-token");
    expect(capture.url).toContain(`/integrations/deliveries/outbound/${ID}/retry`);
    expect(capture.init?.method).toBe("POST");
  } finally {
    globalThis.fetch = original;
  }
});

test("createAutomationRule posts trigger, conditions and action", async () => {
  const capture: Capture = { url: "" };
  const original = stubFetch({ id: ID }, capture);
  try {
    await createAutomationRule(
      ORG,
      {
        name: "Critical incident",
        trigger_event_type: "monitoring.event",
        conditions: { severity_in: ["critical"] },
        action_type: "create_incident",
        action_config: { severity: "critical" },
      },
      "csrf-token",
    );
  } finally {
    globalThis.fetch = original;
  }
  expect(capture.url).toContain(`/organisations/${ORG}/automations`);
  expect(JSON.parse(String(capture.init?.body))).toMatchObject({
    trigger_event_type: "monitoring.event",
    conditions: { severity_in: ["critical"] },
    action_type: "create_incident",
  });
});
