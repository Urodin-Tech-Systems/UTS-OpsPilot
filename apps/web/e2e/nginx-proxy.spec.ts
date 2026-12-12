import { expect, test } from "@playwright/test";

import {
  ORGANISATIONS,
  ORIGIN,
  USERS,
  getSession,
  loginAs,
  resetDatabase,
  sessionCookie,
} from "./helpers";

/**
 * Reverse-proxy integration coverage for WEB-01.
 *
 * Run only with the full local stack (disposable PostgreSQL, OIDC stub, API,
 * production web server and Nginx) already started, and with:
 *
 *   E2E_NGINX_PROXY=1
 *   E2E_BASE_URL=https://localhost:8443
 *   E2E_IGNORE_HTTPS_ERRORS=1
 *   E2E_DB_CONTAINER=<disposable database container>
 *
 * It performs an authenticated site creation through Nginx, which is a real
 * database write, and verifies that cross-site and Origin-less writes are
 * still rejected at the proxy boundary.
 */
test.describe("reverse-proxy public-origin write path", () => {
  test.skip(
    process.env.E2E_NGINX_PROXY !== "1",
    "Set E2E_NGINX_PROXY=1 and point E2E_BASE_URL at the Nginx origin.",
  );

  test.beforeEach(() => {
    resetDatabase();
  });

  test("E2E-PROXY-002 an authenticated write through the public origin succeeds", async ({
    page,
    context,
  }) => {
    await loginAs(page, USERS.admin);

    // The session cookie is issued by FastAPI and forwarded by Next.js and
    // Nginx. The Nginx stack runs HTTPS with SESSION_COOKIE_SECURE=true.
    const cookie = await sessionCookie(context);
    expect(cookie, "session cookie was not forwarded through Nginx").toBeDefined();
    expect(cookie?.httpOnly).toBe(true);
    expect(cookie?.secure).toBe(true);
    expect(cookie?.sameSite).toBe("Lax");
    expect(cookie?.path).toBe("/");

    const session = await getSession(page);
    expect(session.authenticated).toBe(true);
    expect(session.csrf_token).toBeTruthy();

    // Anonymous readiness is routed directly from Nginx to FastAPI.
    const readiness = await context.request.get("/api/v1/health/ready");
    expect(readiness.status()).toBe(200);
    expect(await readiness.json()).toEqual({
      status: "ready",
      database: "available",
    });

    // Baseline browser security headers are present and the Nginx version is
    // not advertised.
    const home = await context.request.get("/");
    expect(home.status()).toBe(200);
    const homeHeaders = home.headers();
    expect(homeHeaders["x-content-type-options"]).toBe("nosniff");
    expect(homeHeaders["x-frame-options"]).toBe("DENY");
    expect(homeHeaders["referrer-policy"]).toBe(
      "strict-origin-when-cross-origin",
    );
    expect(homeHeaders["permissions-policy"]).toContain("camera=()");
    expect(homeHeaders["content-security-policy"]).toContain(
      "default-src 'self'",
    );
    expect(homeHeaders["server"] ?? "").not.toMatch(/nginx\/\d/i);

    const sessionResponse = await context.request.get("/api/v1/auth/session");
    expect(sessionResponse.status()).toBe(200);
    const sessionHeaders = sessionResponse.headers();
    expect(sessionHeaders["access-control-allow-origin"]).toBeUndefined();
    expect(sessionHeaders["authorization"]).toBeUndefined();
    expect(sessionHeaders["www-authenticate"]).toBeUndefined();

    const siteName = `E2E Proxy Site ${Date.now()}`;
    const writePath = `/api/v1/organisations/${ORGANISATIONS.a}/sites`;

    const created = await context.request.post(writePath, {
      headers: {
        Origin: ORIGIN,
        "X-CSRF-Token": session.csrf_token as string,
      },
      data: { name: siteName },
    });
    expect(created.status()).toBe(201);
    expect((await created.json()).name).toBe(siteName);

    // The write is visible through the proxy-backed UI.
    await page.goto(`/organisations/${ORGANISATIONS.a}/inventory`);
    await expect(page.getByRole("heading", { name: siteName })).toBeVisible();

    const crossSite = await context.request.post(writePath, {
      headers: {
        Origin: "https://evil.example",
        "X-CSRF-Token": session.csrf_token as string,
      },
      data: { name: `E2E Cross Site ${Date.now()}` },
    });
    expect(crossSite.status()).toBe(403);

    const missingOrigin = await context.request.post(writePath, {
      headers: { "X-CSRF-Token": session.csrf_token as string },
      data: { name: `E2E Missing Origin ${Date.now()}` },
    });
    expect(missingOrigin.status()).toBe(403);

    // The internal Next.js bind origin is not the public origin and must not
    // be trusted.
    const internalOrigin = await context.request.post(writePath, {
      headers: {
        Origin: "http://127.0.0.1:3000",
        "X-CSRF-Token": session.csrf_token as string,
      },
      data: { name: `E2E Internal Origin ${Date.now()}` },
    });
    expect(internalOrigin.status()).toBe(403);

    // Client-supplied forwarding headers cannot turn a foreign Origin into an
    // accepted one. Nginx overwrites them and the Next.js proxy ignores them.
    const spoofedForwarding = await context.request.post(writePath, {
      headers: {
        Origin: "https://evil.example",
        "X-Forwarded-Host": "localhost:8443",
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Port": "8443",
        "X-Real-IP": "127.0.0.1",
        "X-CSRF-Token": session.csrf_token as string,
      },
      data: { name: `E2E Forwarded Spoof ${Date.now()}` },
    });
    expect(spoofedForwarding.status()).toBe(403);

    // A correct Origin is still rejected when Sec-Fetch-Site says the request
    // is cross-site.
    const crossSiteFetch = await context.request.post(writePath, {
      headers: {
        Origin: ORIGIN,
        "Sec-Fetch-Site": "cross-site",
        "X-CSRF-Token": session.csrf_token as string,
      },
      data: { name: `E2E Fetch Site ${Date.now()}` },
    });
    expect(crossSiteFetch.status()).toBe(403);
  });
});
