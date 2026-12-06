import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const apiBaseUrl = process.env.OPSPILOT_API_BASE_URL ?? "http://localhost:8000";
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
const allowedMethods = new Set(["GET", "POST", "PATCH"]);

function isAllowedPath(route: string): boolean {
  return (
    allowedPaths.has(route) ||
    tenantInventoryAccessPath.test(route) ||
    tenantInventoryRecordPath.test(route)
  );
}
const requestHeaders = ["accept", "content-type", "cookie", "origin", "referer", "x-csrf-token"];
const responseHeaders = ["cache-control", "content-type", "retry-after", "x-request-id"];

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
  const redirect = new URL(location, request.nextUrl.origin);
  if (redirect.origin === request.nextUrl.origin) {
    return `${redirect.pathname}${redirect.search}${redirect.hash}`;
  }
  if (route !== "auth/oidc/start") return null;

  if (configuredIssuerOrigin !== null) {
    return redirect.origin === configuredIssuerOrigin ? redirect.toString() : null;
  }

  const localHttp =
    redirect.protocol === "http:" &&
    ["localhost", "127.0.0.1", "[::1]"].includes(redirect.hostname);
  return redirect.protocol === "https:" || localHttp ? redirect.toString() : null;
}

async function proxy(request: NextRequest, context: RouteContext): Promise<NextResponse> {
  const { path } = await context.params;
  const route = path.join("/");
  if (!isAllowedPath(route) || !allowedMethods.has(request.method)) {
    return NextResponse.json({ code: "NOT_FOUND" }, { status: 404 });
  }

  if (request.method !== "GET") {
    const origin = request.headers.get("origin");
    const fetchSite = request.headers.get("sec-fetch-site");
    if (origin !== request.nextUrl.origin || (fetchSite !== null && fetchSite !== "same-origin")) {
      return NextResponse.json({ code: "CSRF_REJECTED" }, { status: 403 });
    }
  }

  const headers = new Headers();
  for (const name of requestHeaders) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }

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
