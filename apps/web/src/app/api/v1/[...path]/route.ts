import { NextRequest, NextResponse } from "next/server";

import {
  evaluateUnsafeOrigin,
  parsePublicOrigin,
} from "../../../../lib/proxy-origin";

export const dynamic = "force-dynamic";

const apiBaseUrl = process.env.OPSPILOT_API_BASE_URL ?? "http://localhost:8000";
// Public browser origin of this application. Required for unsafe requests;
// a missing or malformed value fails closed instead of trusting Host or
// forwarded headers (which a client can influence).
const publicOrigin = parsePublicOrigin(process.env.OPSPILOT_PUBLIC_ORIGIN);
const allowedPaths = new Set([
  "auth/oidc/start",
  "auth/oidc/callback",
  "auth/session",
  "auth/renew",
  "auth/logout",
  "me",
  "me/organisations",
]);
const uuid = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}";
const tenantInventoryAccessPath = new RegExp(
  `^organisations/${uuid}/inventory/access$`,
  "i",
);
const tenantInventoryRecordPath = new RegExp(
  `^organisations/${uuid}/(sites|assets)(/${uuid}(/(archive|restore))?)?$`,
  "i",
);
// Organisation profile and member administration (P0.3). The member record
// path is the only nested member route; organisation/site/asset suffixes
// beyond the allowlisted shapes stay 404 at the proxy.
const tenantMemberAdminPath = new RegExp(
  `^organisations/${uuid}/(organisation|members(/${uuid})?)$`,
  "i",
);
// Asset accountability transfers (P0.4): initiate/list on the asset,
// complete/cancel on a specific pending transfer. Nothing else under
// transfers/ is forwarded.
const tenantAssetTransferPath = new RegExp(
  `^organisations/${uuid}/assets/${uuid}/transfers(/${uuid}/(complete|cancel))?$`,
  "i",
);
// Audit viewer and CSV export (P0.5): read-only GETs only. The export
// suffix is the only file-shaped route; no audit record path is forwarded.
const tenantAuditPath = new RegExp(
  `^organisations/${uuid}/audit/(events|summary|export\\.csv)$`,
  "i",
);
// Service Registry and Monitoring (MVP 2A): browser routes only. The
// token-authenticated ingestion route (/services/{id}/monitoring-events)
// is intentionally NOT proxied; external senders call the API directly.
const tenantServicePath = new RegExp(
  `^organisations/${uuid}/services(/access|/${uuid}(/(archive|restore|assets|monitoring-events|ingestion-sources(/${uuid}/(rotate|revoke))?))?)?$`,
  "i",
);
// Incident Management (MVP 2B): browser routes only. Manual lifecycle
// actions and create-from-monitoring-event under the service record path.
const tenantIncidentPath = new RegExp(
  `^organisations/${uuid}/incidents(/access|/${uuid}(/(acknowledge|start-investigation|assign|severity|resolve|reopen|close|notes))?)?$`,
  "i",
);
const tenantIncidentFromEventPath = new RegExp(
  `^organisations/${uuid}/services/${uuid}/monitoring-events/${uuid}/incidents$`,
  "i",
);
// Notifications and operational reporting (MVP 2C): own notifications,
// preferences, read state, report summary and CSV export only.
const tenantNotificationPath = new RegExp(
  `^organisations/${uuid}/notifications(/access|/preferences|/read-all|/${uuid}/read)?$`,
  "i",
);
const tenantReportPath = new RegExp(
  `^organisations/${uuid}/reports(/access|/summary|/incidents\\.csv)$`,
  "i",
);
// Integrations & automation (MVP 2D): browser management routes only.
// The token/signature-authenticated inbound ingestion route
// (/integrations/inbound) is intentionally NOT proxied.
const tenantIntegrationPath = new RegExp(
  `^organisations/${uuid}/integrations(/access|/deliveries/(inbound|outbound(/process|/${uuid}/retry)?)|/${uuid}(/(enable|disable|rotate-secret))?)?$`,
  "i",
);
const tenantAutomationPath = new RegExp(
  `^organisations/${uuid}/automations(/access|/executions|/${uuid}(/(enable|disable|executions))?)?$`,
  "i",
);
// Email administration and operational visibility (MVP 3.4): tenant-scoped
// provider, routing, outbox, operations and scheduled-report routes only.
const tenantEmailPath = new RegExp(
  `^organisations/${uuid}/email(/access|/providers(/${uuid}(/(enable|verify|test-send))?)?|/routing(/(broadcast|[a-z_]+))?|/outbox(/process|/${uuid}(/retry)?)?|/operations|/process-due)$`,
  "i",
);
const tenantScheduledReportPath = new RegExp(
  `^organisations/${uuid}/scheduled-reports(/executions|/${uuid}(/run)?)?$`,
  "i",
);
// Customer onboarding and operational readiness (MVP 3.5).
const tenantOnboardingPath = new RegExp(
  `^organisations/${uuid}/onboarding(/complete|/reopen)?$`,
  "i",
);
const allowedMethods = new Set(["GET", "POST", "PATCH", "PUT", "DELETE"]);
const requestIdPattern = /^[A-Za-z0-9._:-]{1,128}$/;

function resolveRequestId(request: NextRequest): string {
  const incoming = request.headers.get("x-request-id");
  if (incoming !== null && requestIdPattern.test(incoming)) return incoming;
  return crypto.randomUUID().replaceAll("-", "");
}

function isAllowedPath(route: string): boolean {
  return (
    allowedPaths.has(route) ||
    tenantInventoryAccessPath.test(route) ||
    tenantInventoryRecordPath.test(route) ||
    tenantMemberAdminPath.test(route) ||
    tenantAssetTransferPath.test(route) ||
    tenantAuditPath.test(route) ||
    tenantServicePath.test(route) ||
    tenantIncidentPath.test(route) ||
    tenantIncidentFromEventPath.test(route) ||
    tenantNotificationPath.test(route) ||
    tenantReportPath.test(route)
    || tenantIntegrationPath.test(route)
    || tenantAutomationPath.test(route)
    || tenantEmailPath.test(route)
    || tenantScheduledReportPath.test(route)
    || tenantOnboardingPath.test(route)
  );
}
const requestHeaders = ["accept", "content-type", "cookie", "origin", "referer", "x-csrf-token"];
const responseHeaders = [
  "cache-control",
  "content-disposition",
  "content-type",
  "retry-after",
  "x-content-type-options",
  "x-request-id",
];

type RouteContext = { params: Promise<{ path: string[] }> };

const configuredIssuerOrigin = (() => {
  const value = process.env.OPSPILOT_OIDC_ISSUER;
  if (!value) return null;
  try {
    return new URL(value).origin;
  } catch {
    return null;
  }
})();

function trustedRedirectTarget(
  route: string,
  location: string,
  request: NextRequest,
): string | null {
  // Resolve relative redirects against the public origin so a browser behind
  // TLS termination stays on the configured public host. If the public origin
  // is not configured, keep the previous internal-origin behaviour for GET
  // flows; unsafe requests already fail closed.
  const sameOriginBase =
    publicOrigin.state === "configured"
      ? publicOrigin.origin
      : request.nextUrl.origin;
  const redirect = new URL(location, sameOriginBase);
  if (redirect.origin === sameOriginBase) {
    return `${redirect.pathname}${redirect.search}${redirect.hash}`;
  }
  if (route !== "auth/oidc/start") return null;

  // Fail closed when the issuer origin is not configured in the web
  // process: accepting any HTTPS (or local HTTP) redirect target would
  // silently widen trust exactly in the misconfigured-deployment case the
  // rest of this proxy fails closed on (missing public origin -> 503).
  // The proxy returns 502 for a null target. OPSPILOT_OIDC_ISSUER is set
  // in every documented deployment (see .env.example and the E2E runners).
  if (configuredIssuerOrigin === null) return null;
  return redirect.origin === configuredIssuerOrigin ? redirect.toString() : null;
}

async function proxy(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { path } = await context.params;
  const route = path.join("/");
  if (!isAllowedPath(route) || !allowedMethods.has(request.method)) {
    return NextResponse.json({ code: "NOT_FOUND" }, { status: 404 });
  }

  if (request.method !== "GET") {
    const decision = evaluateUnsafeOrigin({
      config: publicOrigin,
      requestOrigin: request.headers.get("origin"),
      fetchSite: request.headers.get("sec-fetch-site"),
    });
    if (!decision.allowed) {
      return NextResponse.json(
        { code: decision.code },
        { status: decision.status },
      );
    }
  }

  const requestId = resolveRequestId(request);
  const headers = new Headers();
  for (const name of requestHeaders) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  headers.set("x-request-id", requestId);

  try {
    const upstream = await fetch(`${apiBaseUrl}/api/v1/${route}${request.nextUrl.search}`, {
      method: request.method,
      headers,
      body: request.method === "GET" ? undefined : await request.arrayBuffer(),
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(8_000),
    });
    const outputHeaders = new Headers();
    for (const name of responseHeaders) {
      const value = upstream.headers.get(name);
      if (value !== null) outputHeaders.set(name, value);
    }
    // Prefer the upstream echo, but keep correlation even if an older API
    // build does not return the header.
    outputHeaders.set(
      "x-request-id",
      upstream.headers.get("x-request-id") ?? requestId,
    );
    const location = upstream.headers.get("location");
    if (location !== null) {
      const target = trustedRedirectTarget(route, location, request);
      if (target === null) {
        return NextResponse.json({ code: "UPSTREAM_UNAVAILABLE" }, { status: 502 });
      }
      outputHeaders.set("location", target);
    }

    const response = new NextResponse(upstream.body, {
      status: upstream.status,
      headers: outputHeaders,
    });
    for (const cookie of upstream.headers.getSetCookie()) {
      response.headers.append("set-cookie", cookie);
    }
    return response;
  } catch {
    return NextResponse.json({ code: "UPSTREAM_UNAVAILABLE" }, { status: 503 });
  }
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
export const PUT = proxy;
export const DELETE = proxy;
