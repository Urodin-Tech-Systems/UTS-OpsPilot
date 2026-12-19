import { expect, test } from "@playwright/test";
import { NextRequest } from "next/server";

// The route module reads its upstream base URL at import time. Point it at an
// unroutable host because every request is served by the stubbed fetch below.
process.env.OPSPILOT_API_BASE_URL = "http://upstream.invalid";

const originalFetch = globalThis.fetch;

const SESSION_COOKIE =
  "opspilot_session=session-token; Path=/; Max-Age=3600; HttpOnly; Secure; SameSite=Lax";
const BINDING_COOKIE =
  'opspilot_oidc_binding=""; expires=Thu, 01 Jan 1970 00:00:00 GMT; Path=/api/v1/auth/oidc; ' +
  "Max-Age=0; HttpOnly; Secure; SameSite=Lax";
const THEME_COOKIE = "theme=dark; Path=/settings; Max-Age=60; SameSite=Strict";

function upstreamResponse(
  cookies: string[] | null,
  extraHeaders: Record<string, string> = {},
): Response {
  const headers = new Headers();
  for (const [name, value] of Object.entries(extraHeaders)) {
    headers.set(name, value);
  }
  for (const cookie of cookies ?? []) {
    headers.append("set-cookie", cookie);
  }
  return new Response(null, { status: 200, headers });
}

async function proxyGetWithUpstreamHeaders(
  cookies: string[] | null,
  extraHeaders: Record<string, string> = {},
  requestHeaders: Record<string, string> = {},
): Promise<{ response: Response; upstream: Headers }> {
  let upstream: Headers | null = null;
  globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
    upstream = new Headers(init?.headers);
    return upstreamResponse(cookies, extraHeaders);
  }) as unknown as typeof fetch;
  try {
    const { GET } = await import("./route");
    const response = await GET(
      new NextRequest("http://localhost:3000/api/v1/auth/session", {
        headers: requestHeaders,
      }),
      {
        params: Promise.resolve({ path: ["auth", "session"] }),
      },
    );
    return { response, upstream: upstream ?? new Headers() };
  } finally {
    globalThis.fetch = originalFetch;
  }
}

async function proxyGet(
  cookies: string[] | null,
  extraHeaders: Record<string, string> = {},
  requestHeaders: Record<string, string> = {},
): Promise<Response> {
  return (await proxyGetWithUpstreamHeaders(cookies, extraHeaders, requestHeaders))
    .response;
}

test.afterAll(() => {
  globalThis.fetch = originalFetch;
});

async function proxyGetPath(path: string[]): Promise<Response> {
  globalThis.fetch = (async () =>
    upstreamResponse(null)) as unknown as typeof fetch;
  try {
    const { GET } = await import("./route");
    return await GET(
      new NextRequest(
        `http://localhost:3000/api/v1/${path.join("/")}`,
      ),
      { params: Promise.resolve({ path }) },
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
}

// P0.3 regression: the proxy allowlist omitted the organisation/member
// routes, so the browser received a proxy 404 ("Organisation not found")
// for an organisation the caller owned. Only the exact member-admin
// shapes may pass; anything else stays 404 at the proxy.
test.describe("proxy member administration allowlist", () => {
  const org = "c0000000-0000-4000-8000-000000000001";
  const member = "d0000000-0000-4000-8000-000000000002";

  const allowed: string[][] = [
    ["organisations", org, "organisation"],
    ["organisations", org, "members"],
    ["organisations", org, "members", member],
  ];
  for (const path of allowed) {
    test(`forwards ${path.join("/")}`, async () => {
      const response = await proxyGetPath(path);
      expect(response.status).toBe(200);
    });
  }

  const rejected: string[][] = [
    ["organisations", org, "members", member, "extra"],
    ["organisations", org, "organisation", "extra"],
    ["organisations", "not-a-uuid", "members"],
    ["organisations", org, "members", "not-a-uuid"],
    ["organisations", org, "ownership"],
  ];
  for (const path of rejected) {
    test(`rejects ${path.join("/")}`, async () => {
      const response = await proxyGetPath(path);
      expect(response.status).toBe(404);
    });
  }
});

// P0.4: asset transfer shapes pass; deeper or lookalike paths do not.
test.describe("proxy asset transfer allowlist", () => {
  const org = "c0000000-0000-4000-8000-000000000001";
  const asset = "d0000000-0000-4000-8000-000000000002";
  const transfer = "e0000000-0000-4000-8000-000000000003";

  const allowed: string[][] = [
    ["organisations", org, "assets", asset, "transfers"],
    ["organisations", org, "assets", asset, "transfers", transfer, "complete"],
    ["organisations", org, "assets", asset, "transfers", transfer, "cancel"],
  ];
  for (const path of allowed) {
    test(`forwards ${path.join("/")}`, async () => {
      const response = await proxyGetPath(path);
      expect(response.status).toBe(200);
    });
  }

  const rejected: string[][] = [
    ["organisations", org, "assets", asset, "transfers", transfer],
    ["organisations", org, "assets", asset, "transfers", transfer, "approve"],
    ["organisations", org, "assets", asset, "transfers", transfer, "complete", "extra"],
    ["organisations", org, "assets", "not-a-uuid", "transfers"],
  ];
  for (const path of rejected) {
    test(`rejects ${path.join("/")}`, async () => {
      const response = await proxyGetPath(path);
      expect(response.status).toBe(404);
    });
  }
});

// P0.5: read-only audit viewer and CSV export shapes pass; record-level
// or mutating audit paths do not.
test.describe("proxy audit viewer allowlist", () => {
  const org = "c0000000-0000-4000-8000-000000000001";
  const event = "d0000000-0000-4000-8000-000000000002";
  const allowed: string[][] = [
    ["organisations", org, "audit", "events"],
    ["organisations", org, "audit", "summary"],
    ["organisations", org, "audit", "export.csv"],
  ];
  for (const path of allowed) {
    test(`forwards ${path.join("/")}`, async () => {
      const response = await proxyGetPath(path);
      expect(response.status).toBe(200);
    });
  }
  const rejected: string[][] = [
    ["organisations", org, "audit"],
    ["organisations", org, "audit", event],
    ["organisations", org, "audit", "events", event],
    ["organisations", org, "audit", "export"],
    ["organisations", org, "audit", "summary", "extra"],
    ["organisations", "not-a-uuid", "audit", "events"],
  ];
  for (const path of rejected) {
    test(`rejects ${path.join("/")}`, async () => {
      const response = await proxyGetPath(path);
      expect(response.status).toBe(404);
    });
  }
});

// MVP 2A: browser service-registry shapes pass; the token ingestion
// route has no organisations prefix and is never proxied, and lookalike
// or record-level service paths do not pass.
test.describe("proxy service registry allowlist", () => {
  const org = "c0000000-0000-4000-8000-000000000001";
  const svc = "d0000000-0000-4000-8000-000000000002";
  const allowed: string[][] = [
    ["organisations", org, "services"],
    ["organisations", org, "services", "access"],
    ["organisations", org, "services", svc],
    ["organisations", org, "services", svc, "monitoring-events"],
    ["organisations", org, "services", svc, "ingestion-sources"],
  ];
  for (const path of allowed) {
    test(`forwards ${path.join("/")}`, async () => {
      const response = await proxyGetPath(path);
      expect(response.status).toBe(200);
    });
  }
  const rejected: string[][] = [
    ["services", svc, "monitoring-events"],
    ["organisations", org, "services", "access", "extra"],
    ["organisations", org, "services", svc, "monitoring-events", "extra"],
    ["organisations", org, "services", svc, "ingestion-sources", svc],
    ["organisations", "not-a-uuid", "services", "access"],
  ];
  for (const path of rejected) {
    test(`rejects ${path.join("/")}`, async () => {
      const response = await proxyGetPath(path);
      expect(response.status).toBe(404);
    });
  }
});

// MVP 2B: browser incident shapes pass, including create-from-event
// under the service record path; lookalikes do not pass.
test.describe("proxy incident allowlist", () => {
  const org = "c0000000-0000-4000-8000-000000000001";
  const svc = "d0000000-0000-4000-8000-000000000002";
  const incident = "e0000000-0000-4000-8000-000000000003";
  const allowed: string[][] = [
    ["organisations", org, "incidents"],
    ["organisations", org, "incidents", "access"],
    ["organisations", org, "incidents", incident],
    ["organisations", org, "incidents", incident, "acknowledge"],
    ["organisations", org, "incidents", incident, "resolve"],
    ["organisations", org, "incidents", incident, "notes"],
    ["organisations", org, "services", svc, "monitoring-events", incident, "incidents"],
  ];
  for (const path of allowed) {
    test(`forwards ${path.join("/")}`, async () => {
      const response = await proxyGetPath(path);
      expect(response.status).toBe(200);
    });
  }
  const rejected: string[][] = [
    ["organisations", org, "incidents", "access", "extra"],
    ["organisations", org, "incidents", incident, "delete"],
    ["organisations", org, "incidents", incident, "resolve", "extra"],
    ["organisations", org, "services", svc, "monitoring-events", incident],
    ["organisations", "not-a-uuid", "incidents", "access"],
  ];
  for (const path of rejected) {
    test(`rejects ${path.join("/")}`, async () => {
      const response = await proxyGetPath(path);
      expect(response.status).toBe(404);
    });
  }
});

test.describe("MVP 3.5 onboarding proxy allowlist", () => {
  const org = "c0000000-0000-4000-8000-000000000001";

  test("allows only onboarding read, complete and reopen shapes", async () => {
    for (const path of [
      ["organisations", org, "onboarding"],
      ["organisations", org, "onboarding", "complete"],
      ["organisations", org, "onboarding", "reopen"],
    ]) {
      const response = await proxyGetPath(path);
      expect(response.status, path.join("/")).toBe(200);
    }
  });

  test("rejects onboarding lookalikes and invalid tenant selectors", async () => {
    for (const path of [
      ["organisations", org, "onboarding", "extra"],
      ["organisations", org, "onboarding", "complete", "extra"],
      ["organisations", org, "onboarding", "settings"],
      ["organisations", "not-a-uuid", "onboarding"],
      ["organisations", org, "onboarding", "delete"],
    ]) {
      const response = await proxyGetPath(path);
      expect(response.status, path.join("/")).toBe(404);
    }
  });
});

test.describe("proxy Set-Cookie forwarding", () => {
  test("forwards multiple independent cookies without combining or dropping", async () => {
    const response = await proxyGet([
      SESSION_COOKIE,
      BINDING_COOKIE,
      THEME_COOKIE,
    ]);

    const forwarded = response.headers.getSetCookie();
    expect(forwarded).toHaveLength(3);
    // Byte-for-byte preservation proves attributes, paths, expiry dates and
    // the comma inside Expires survive instead of being re-serialised.
    expect(forwarded).toEqual([SESSION_COOKIE, BINDING_COOKIE, THEME_COOKIE]);
    expect(forwarded[0]).not.toContain("opspilot_oidc_binding");
    expect(forwarded[1]).not.toContain("opspilot_session");
    expect(forwarded[2]).not.toContain("opspilot_session");
  });

  test("preserves a single cookie unchanged", async () => {
    const response = await proxyGet([BINDING_COOKIE]);
    expect(response.headers.getSetCookie()).toEqual([BINDING_COOKIE]);
  });

  test("forwards no cookie header when the upstream sends none", async () => {
    const response = await proxyGet(null);
    expect(response.headers.getSetCookie()).toEqual([]);
    expect(response.headers.get("set-cookie")).toBeNull();
  });

  test("copies only allowlisted upstream response headers", async () => {
    const response = await proxyGet([SESSION_COOKIE], {
      "cache-control": "no-store",
      "content-type": "application/json",
      "x-request-id": "req-1",
      authorization: "Bearer upstream-secret",
      "x-upstream-internal": "leak",
      "www-authenticate": "Basic",
      "access-control-allow-origin": "*",
    });

    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(response.headers.get("x-request-id")).toBe("req-1");
    expect(response.headers.get("authorization")).toBeNull();
    expect(response.headers.get("x-upstream-internal")).toBeNull();
    expect(response.headers.get("www-authenticate")).toBeNull();
    expect(response.headers.get("access-control-allow-origin")).toBeNull();
    expect(response.headers.getSetCookie()).toEqual([SESSION_COOKIE]);
  });
});

test.describe("proxy request correlation", () => {
  test("forwards a well-formed request ID to the API", async () => {
    const { response, upstream } = await proxyGetWithUpstreamHeaders(
      null,
      {},
      { "x-request-id": "trace-abc.123:span-4" },
    );

    expect(upstream.get("x-request-id")).toBe("trace-abc.123:span-4");
    expect(response.headers.get("x-request-id")).toBe("trace-abc.123:span-4");
  });

  test("replaces a malformed request ID instead of forwarding it", async () => {
    const { response, upstream } = await proxyGetWithUpstreamHeaders(
      null,
      {},
      { "x-request-id": "bad value\n" },
    );

    const forwarded = upstream.get("x-request-id");
    expect(forwarded).toMatch(/^[0-9a-f]{32}$/);
    expect(forwarded).not.toContain("bad value");
    expect(response.headers.get("x-request-id")).toBe(forwarded);
  });

  test("generates a request ID when the client sends none", async () => {
    const { response, upstream } = await proxyGetWithUpstreamHeaders(null, {});

    const forwarded = upstream.get("x-request-id");
    expect(forwarded).toMatch(/^[0-9a-f]{32}$/);
    expect(response.headers.get("x-request-id")).toBe(forwarded);
  });

  test("keeps the generated ID even if the upstream omits it", async () => {
    const { response } = await proxyGetWithUpstreamHeaders(null, {});
    expect(response.headers.get("x-request-id")).toMatch(/^[0-9a-f]{32}$/);
  });
});

test.describe("MVP 2C notification and report proxy paths", () => {
  const org = "c0000000-0000-4000-8000-000000000001";
  const member = "d0000000-0000-4000-8000-000000000002";

  test("allows notification and report browser routes", async () => {
    for (const path of [
      ["organisations", org, "notifications"],
      ["organisations", org, "notifications", "access"],
      ["organisations", org, "notifications", "preferences"],
      ["organisations", org, "reports", "access"],
      ["organisations", org, "reports", "summary"],
      ["organisations", org, "reports", "incidents.csv"],
    ]) {
      const response = await proxyGetPath(path);
      expect(response.status, path.join("/")).toBe(200);
    }
  });

  test("rejects notification and report paths outside the allowlist", async () => {
    for (const path of [
      ["organisations", org, "notifications", member],
      ["organisations", org, "notifications", member, "read", "extra"],
      ["organisations", org, "reports"],
      ["organisations", org, "reports", "incidents.pdf"],
      ["organisations", org, "reports", "summary", "extra"],
    ]) {
      const response = await proxyGetPath(path);
      expect(response.status, path.join("/")).toBe(404);
    }
  });
});

test.describe("MVP 2D integration and automation proxy paths", () => {
  const org = "c0000000-0000-4000-8000-000000000001";
  const id = "d0000000-0000-4000-8000-000000000002";

  test("allows browser management routes", async () => {
    for (const path of [
      ["organisations", org, "integrations"],
      ["organisations", org, "integrations", "access"],
      ["organisations", org, "integrations", id],
      ["organisations", org, "integrations", id, "enable"],
      ["organisations", org, "integrations", id, "rotate-secret"],
      ["organisations", org, "integrations", "deliveries", "inbound"],
      ["organisations", org, "integrations", "deliveries", "outbound"],
      ["organisations", org, "integrations", "deliveries", "outbound", "process"],
      ["organisations", org, "integrations", "deliveries", "outbound", id, "retry"],
      ["organisations", org, "automations"],
      ["organisations", org, "automations", "access"],
      ["organisations", org, "automations", "executions"],
      ["organisations", org, "automations", id, "executions"],
    ]) {
      const response = await proxyGetPath(path);
      expect(response.status, path.join("/")).toBe(200);
    }
  });

  test("allows email administration and scheduled report routes", async () => {
    for (const path of [
      ["organisations", org, "email", "access"],
      ["organisations", org, "email", "providers"],
      ["organisations", org, "email", "providers", id],
      ["organisations", org, "email", "providers", id, "enable"],
      ["organisations", org, "email", "providers", id, "verify"],
      ["organisations", org, "email", "providers", id, "test-send"],
      ["organisations", org, "email", "routing"],
      ["organisations", org, "email", "routing", "scheduled_report"],
      ["organisations", org, "email", "outbox"],
      ["organisations", org, "email", "outbox", id],
      ["organisations", org, "email", "outbox", id, "retry"],
      ["organisations", org, "email", "operations"],
      ["organisations", org, "email", "process-due"],
      ["organisations", org, "scheduled-reports"],
      ["organisations", org, "scheduled-reports", "executions"],
      ["organisations", org, "scheduled-reports", id],
      ["organisations", org, "scheduled-reports", id, "run"],
    ]) {
      const response = await proxyGetPath(path);
      expect(response.status, path.join("/")).toBe(200);
    }
  });

  test("never proxies the token-authenticated inbound ingestion route", async () => {
    for (const path of [
      ["integrations", "inbound"],
      ["organisations", org, "integrations", id, "secret"],
      ["organisations", org, "integrations", "deliveries"],
      ["organisations", org, "integrations", "deliveries", "outbound", id],
      ["organisations", org, "automations", id, "trigger"],
      ["organisations", org, "automations", "executions", id],
      ["organisations", org, "email", "providers", id, "secret"],
      ["organisations", org, "email", "messages"],
      ["organisations", org, "scheduled-reports", id, "extra"],
      ["email", "platform"],
    ]) {
      const response = await proxyGetPath(path);
      expect(response.status, path.join("/")).toBe(404);
    }
  });
});
