/**
 * Origin policy for the same-origin API proxy.
 *
 * The proxy can run behind a TLS-terminating reverse proxy (Nginx). The
 * browser's Origin header must therefore be compared with an explicitly
 * configured public application origin. It must never be compared with the
 * internal address Next.js is bound to, and forwarded headers such as
 * X-Forwarded-Host or X-Forwarded-Proto are client-controlled and are not used
 * to make the decision here.
 */

export type PublicOriginConfig =
  | { state: "configured"; origin: string }
  | { state: "missing" }
  | { state: "invalid" };

export type OriginDecision =
  | { allowed: true }
  | {
      allowed: false;
      status: 403 | 503;
      code: "CSRF_REJECTED" | "ORIGIN_NOT_CONFIGURED";
    };

const ALLOWED_PROTOCOLS = new Set(["http:", "https:"]);

function parseOrigin(value: string | null | undefined): URL | null {
  const candidate = value?.trim();
  if (!candidate) return null;

  let parsed: URL;
  try {
    parsed = new URL(candidate);
  } catch {
    return null;
  }

  if (!ALLOWED_PROTOCOLS.has(parsed.protocol)) return null;
  if (parsed.username !== "" || parsed.password !== "") return null;
  if (parsed.pathname !== "/" || parsed.search !== "" || parsed.hash !== "") {
    return null;
  }
  return parsed;
}

/**
 * Parse the configured public origin.
 *
 * Only an absolute http(s) origin is accepted. A path, query, fragment or
 * embedded credentials make the configuration invalid so that a typo fails
 * closed instead of silently accepting unexpected origins.
 */
export function parsePublicOrigin(
  value: string | null | undefined,
): PublicOriginConfig {
  const candidate = value?.trim();
  if (!candidate) return { state: "missing" };

  const parsed = parseOrigin(candidate);
  if (parsed === null) return { state: "invalid" };
  return { state: "configured", origin: parsed.origin };
}

/**
 * Normalise an Origin header value to its serialised origin.
 *
 * The browser Origin header has no path, query or fragment. Anything else is
 * rejected rather than coerced, and an opaque "null" origin is rejected.
 */
export function normalizeRequestOrigin(
  value: string | null | undefined,
): string | null {
  return parseOrigin(value)?.origin ?? null;
}

/**
 * Decide whether an unsafe (non-GET) request carries an acceptable Origin.
 *
 * Order of checks:
 * 1. `Sec-Fetch-Site`, when present, must be `same-origin`.
 * 2. The public origin must be configured; otherwise the proxy fails closed
 *    with 503 so a deployment misconfiguration cannot silently widen access.
 * 3. The Origin header must be present and exactly equal to the configured
 *    public origin.
 */
export function evaluateUnsafeOrigin(input: {
  config: PublicOriginConfig;
  requestOrigin: string | null;
  fetchSite: string | null;
}): OriginDecision {
  if (input.fetchSite !== null && input.fetchSite !== "same-origin") {
    return { allowed: false, status: 403, code: "CSRF_REJECTED" };
  }

  if (input.config.state !== "configured") {
    return {
      allowed: false,
      status: 503,
      code: "ORIGIN_NOT_CONFIGURED",
    };
  }

  const requestOrigin = normalizeRequestOrigin(input.requestOrigin);
  if (requestOrigin === null || requestOrigin !== input.config.origin) {
    return { allowed: false, status: 403, code: "CSRF_REJECTED" };
  }

  return { allowed: true };
}
