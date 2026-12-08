import { expect, test } from "@playwright/test";

import {
  ORGANISATIONS,
  ORIGIN,
  USERS,
  getSession,
  loginAs,
  resetDatabase,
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

    const session = await getSession(page);
    expect(session.authenticated).toBe(true);
    expect(session.csrf_token).toBeTruthy();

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
  });
});
