import { expect, test } from "@playwright/test";

import {
  evaluateUnsafeOrigin,
  normalizeRequestOrigin,
  parsePublicOrigin,
} from "./proxy-origin";

const CONFIGURED = { state: "configured", origin: "https://opspilot.example" } as const;

test.describe("public origin configuration", () => {
  test("accepts an absolute https origin and normalises the default port", () => {
    expect(parsePublicOrigin("https://opspilot.example")).toEqual(CONFIGURED);
    expect(parsePublicOrigin("https://opspilot.example:443")).toEqual(CONFIGURED);
    expect(parsePublicOrigin("  https://opspilot.example/  ")).toEqual(CONFIGURED);
  });

  test("accepts an explicit local development origin", () => {
    expect(parsePublicOrigin("http://localhost:3000")).toEqual({
      state: "configured",
      origin: "http://localhost:3000",
    });
    expect(parsePublicOrigin("https://localhost:8443")).toEqual({
      state: "configured",
      origin: "https://localhost:8443",
    });
  });

  test("reports missing configuration instead of defaulting", () => {
    expect(parsePublicOrigin(undefined)).toEqual({ state: "missing" });
    expect(parsePublicOrigin(null)).toEqual({ state: "missing" });
    expect(parsePublicOrigin("")).toEqual({ state: "missing" });
    expect(parsePublicOrigin("   ")).toEqual({ state: "missing" });
  });

  test("rejects malformed or non-origin configuration values", () => {
    for (const value of [
      "not a url",
      "opspilot.example",
      "ftp://opspilot.example",
      "https://opspilot.example/path",
      "https://opspilot.example?query=1",
      "https://opspilot.example#fragment",
      "https://user:pass@opspilot.example",
    ]) {
      expect(parsePublicOrigin(value), value).toEqual({ state: "invalid" });
    }
  });
});

test.describe("request origin normalisation", () => {
  test("normalises valid browser Origin values", () => {
    expect(normalizeRequestOrigin("https://opspilot.example")).toBe(
      "https://opspilot.example",
    );
    expect(normalizeRequestOrigin("https://opspilot.example:443")).toBe(
      "https://opspilot.example",
    );
    expect(normalizeRequestOrigin("HTTPS://OPSPILOT.EXAMPLE")).toBe(
      "https://opspilot.example",
    );
  });

  test("rejects missing, opaque and malformed Origin values", () => {
    for (const value of [
      null,
      "",
      "null",
      "https://opspilot.example/path",
      "https://opspilot.example?query=1",
      "javascript:alert(1)",
    ]) {
      expect(normalizeRequestOrigin(value), String(value)).toBeNull();
    }
  });
});

test.describe("unsafe request origin decisions", () => {
  test("allows a write carrying the configured public Origin", () => {
    expect(
      evaluateUnsafeOrigin({
        config: CONFIGURED,
        requestOrigin: "https://opspilot.example",
        fetchSite: "same-origin",
      }),
    ).toEqual({ allowed: true });
  });

  test("allows a write when Sec-Fetch-Site is absent", () => {
    expect(
      evaluateUnsafeOrigin({
        config: CONFIGURED,
        requestOrigin: "https://opspilot.example",
        fetchSite: null,
      }),
    ).toEqual({ allowed: true });
  });

  test("rejects a cross-site or same-site request", () => {
    for (const fetchSite of ["cross-site", "same-site", "none"]) {
      expect(
        evaluateUnsafeOrigin({
          config: CONFIGURED,
          requestOrigin: "https://opspilot.example",
          fetchSite,
        }),
      ).toEqual({ allowed: false, status: 403, code: "CSRF_REJECTED" });
    }
  });

  test("rejects missing, foreign, internal and scheme-mismatched origins", () => {
    for (const requestOrigin of [
      null,
      "null",
      "https://evil.example",
      "https://opspilot.example.evil.example",
      "http://opspilot.example",
      "http://localhost:3000",
    ]) {
      expect(
        evaluateUnsafeOrigin({
          config: CONFIGURED,
          requestOrigin,
          fetchSite: "same-origin",
        }),
        String(requestOrigin),
      ).toEqual({ allowed: false, status: 403, code: "CSRF_REJECTED" });
    }
  });

  test("fails closed with 503 when the public origin is missing", () => {
    expect(
      evaluateUnsafeOrigin({
        config: { state: "missing" },
        requestOrigin: "https://opspilot.example",
        fetchSite: "same-origin",
      }),
    ).toEqual({
      allowed: false,
      status: 503,
      code: "ORIGIN_NOT_CONFIGURED",
    });
  });

  test("fails closed with 503 when the public origin is invalid", () => {
    expect(
      evaluateUnsafeOrigin({
        config: { state: "invalid" },
        requestOrigin: "https://opspilot.example",
        fetchSite: "same-origin",
      }),
    ).toEqual({
      allowed: false,
      status: 503,
      code: "ORIGIN_NOT_CONFIGURED",
    });
  });

  test("does not let forwarded headers influence the decision", () => {
    // The evaluator accepts only Origin and Sec-Fetch-Site. A request that
    // claims the public host through forwarded headers but sends a foreign
    // Origin must still be rejected.
    expect(
      evaluateUnsafeOrigin({
        config: CONFIGURED,
        requestOrigin: "https://attacker.example",
        fetchSite: "same-origin",
      }),
    ).toEqual({ allowed: false, status: 403, code: "CSRF_REJECTED" });
  });
});
