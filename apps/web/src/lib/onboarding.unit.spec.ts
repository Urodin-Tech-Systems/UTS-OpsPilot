import { expect, test } from "@playwright/test";

import {
  completeOnboarding,
  fetchOnboarding,
  reopenOnboarding,
} from "./onboarding";

const ORG = "c0000000-0000-4000-8000-000000000001";

type Capture = { url: string; init?: RequestInit };

function stubFetch(status: number, body: unknown, capture: Capture) {
  const original = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    capture.url = String(input);
    capture.init = init;
    return new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  }) as typeof fetch;
  return original;
}

function headersOf(init?: RequestInit): Record<string, string> {
  return (init?.headers ?? {}) as Record<string, string>;
}

test("onboarding helpers use tenant-scoped routes and CSRF header", async () => {
  const capture: Capture = { url: "" };
  const original = stubFetch(200, { state: "ready" }, capture);
  try {
    await fetchOnboarding(ORG);
    expect(capture.url).toBe(`/api/v1/organisations/${ORG}/onboarding`);
    expect(capture.init?.method).toBe("GET");

    await completeOnboarding(ORG, "csrf-token");
    expect(capture.url).toBe(
      `/api/v1/organisations/${ORG}/onboarding/complete`,
    );
    expect(capture.init?.method).toBe("POST");
    expect(headersOf(capture.init)["X-CSRF-Token"]).toBe("csrf-token");

    await reopenOnboarding(ORG, "csrf-token");
    expect(capture.url).toBe(`/api/v1/organisations/${ORG}/onboarding/reopen`);
    expect(capture.init?.method).toBe("POST");
    expect(headersOf(capture.init)["X-CSRF-Token"]).toBe("csrf-token");
  } finally {
    globalThis.fetch = original;
  }
});

test("onboarding mutations fail closed when CSRF token is missing", async () => {
  const capture: Capture = { url: "" };
  const original = stubFetch(200, {}, capture);
  try {
    await expect(completeOnboarding(ORG, "")).rejects.toMatchObject({
      code: "CSRF_MISSING",
    });
    expect(capture.url).toBe("");
  } finally {
    globalThis.fetch = original;
  }
});

test("onboarding not-ready conflict is mapped to a safe message", async () => {
  const capture: Capture = { url: "" };
  const original = stubFetch(
    409,
    { detail: { code: "ONBOARDING_NOT_READY" } },
    capture,
  );
  try {
    await expect(completeOnboarding(ORG, "csrf-token")).rejects.toMatchObject({
      status: 409,
      code: "ONBOARDING_NOT_READY",
      message: "Required steps are not complete.",
    });
  } finally {
    globalThis.fetch = original;
  }
});
