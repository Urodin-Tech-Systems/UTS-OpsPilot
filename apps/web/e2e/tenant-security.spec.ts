import { expect, test } from "@playwright/test";

import {
  ACCOUNTS,
  API_ORIGIN,
  ORGANISATIONS,
  ORIGIN,
  USERS,
  beginSignIn,
  expectNoSeriousA11yViolations,
  getSession,
  loginAs,
  resetDatabase,
  sessionCookie,
  setDatabaseRunning,
  setStubIdentity,
} from "./helpers";

function setCookieHeaders(response: {
  headersArray: () => { name: string; value: string }[];
}): string[] {
  return response
    .headersArray()
    .filter((header) => header.name.toLowerCase() === "set-cookie")
    .map((header) => header.value);
}

test.beforeEach(() => {
  resetDatabase();
});

test.describe("tenant isolation, CSRF, proxy and accessibility", () => {
  test("E2E-TENANT-001 a no-membership user sees no organisation data", async ({
    page,
    context,
  }) => {
    await loginAs(page, USERS.noMembership);

    await expect(page.getByText(/no organization access yet/i)).toBeVisible();
    await expect(page.getByText("E2E Organisation A")).toHaveCount(0);
    await expect(page.getByText("E2E Organisation B")).toHaveCount(0);

    const denied = await context.request.get(
      `/api/v1/organisations/${ORGANISATIONS.a}/inventory/access`,
    );
    expect(denied.status()).toBe(403);
  });

  test("E2E-TENANT-002 a forged organisation selector is denied", async ({
    page,
    context,
  }) => {
    await loginAs(page, USERS.active);

    const denied = await context.request.get(
      `/api/v1/organisations/${ORGANISATIONS.b}/inventory/access`,
    );
    expect(denied.status()).toBe(403);
    expect(await denied.text()).not.toContain("E2E Organisation B");
  });

  test("E2E-TENANT-003 the active member reads only the own tenant", async ({
    page,
    context,
  }) => {
    await loginAs(page, USERS.active);

    const own = await context.request.get(
      `/api/v1/organisations/${ORGANISATIONS.a}/inventory/access`,
    );
    expect(own.status()).toBe(200);
    expect(await own.json()).toMatchObject({
      organisation_id: ORGANISATIONS.a,
      name: "E2E Organisation A",
      role: "member",
      permissions: ["inventory.read", "inventory.write"],
    });

    const foreign = await context.request.get(
      `/api/v1/organisations/${ORGANISATIONS.b}/inventory/access`,
    );
    expect(foreign.status()).toBe(403);
  });

  test("E2E-TENANT-003 a viewer receives read-only inventory access", async ({
    page,
    context,
  }) => {
    await loginAs(page, USERS.viewer);

    const own = await context.request.get(
      `/api/v1/organisations/${ORGANISATIONS.a}/inventory/access`,
    );
    expect(own.status()).toBe(200);
    expect(await own.json()).toMatchObject({
      role: "viewer",
      permissions: ["inventory.read"],
    });
  });

  test("E2E-CSRF-001 logout rejects missing/wrong CSRF and a wrong Origin", async ({
    page,
    context,
  }) => {
    await loginAs(page, USERS.active);
    const session = await getSession(page);
    expect(session.csrf_token).toBeTruthy();

    const missing = await context.request.post("/api/v1/auth/logout", {
      headers: { Origin: ORIGIN },
    });
    expect(missing.status()).toBe(403);

    const wrongOrigin = await context.request.post("/api/v1/auth/logout", {
      headers: {
        Origin: "https://evil.example",
        "X-CSRF-Token": session.csrf_token as string,
      },
    });
    expect(wrongOrigin.status()).toBe(403);

    expect((await context.request.get("/api/v1/me")).status()).toBe(200);

    const accepted = await context.request.post("/api/v1/auth/logout", {
      headers: {
        Origin: ORIGIN,
        "X-CSRF-Token": session.csrf_token as string,
      },
    });
    expect(accepted.status()).toBe(200);
    expect((await context.request.get("/api/v1/me")).status()).toBe(401);
  });

  test("E2E-PROXY-001 direct and non-allowlisted requests are denied", async ({
    page,
    context,
    request,
  }) => {
    const direct = await request.get("/api/v1/me");
    expect(direct.status()).toBe(401);

    await loginAs(page, USERS.viewer);
    const nonAllowlisted = await context.request.get("/api/v1/admin");
    expect(nonAllowlisted.status()).toBe(404);

    const spoofed = await context.request.get("/api/v1/me", {
      headers: {
        "X-User-Id": ACCOUNTS.active,
        "X-Organisation-Id": ORGANISATIONS.a,
      },
    });
    expect(spoofed.status()).toBe(200);
    const spoofedBody = await spoofed.json();
    expect(spoofedBody.account_id).toBe(ACCOUNTS.viewer);
  });

  test("E2E-PROXY-001 a forged selector header does not grant a foreign tenant", async ({
    page,
    context,
  }) => {
    await loginAs(page, USERS.active);

    const foreign = await context.request.get(
      `/api/v1/organisations/${ORGANISATIONS.b}/inventory/access`,
      {
        headers: {
          "X-Organisation-Id": ORGANISATIONS.b,
          "X-Tenant-Id": ORGANISATIONS.b,
        },
      },
    );
    expect(foreign.status()).toBe(403);
  });

  test("E2E-PROXY-001 the proxy preserves Set-Cookie and the API emits no permissive CORS", async ({
    page,
    context,
    request,
  }) => {
    await loginAs(page, USERS.active);
    const session = await getSession(page);

    const logout = await context.request.post("/api/v1/auth/logout", {
      headers: {
        Origin: ORIGIN,
        "X-CSRF-Token": session.csrf_token as string,
      },
    });
    expect(logout.status()).toBe(200);
    const setCookie = logout.headers()["set-cookie"] ?? "";
    expect(setCookie).toContain("opspilot_session=");
    expect(setCookie.toLowerCase()).toContain("httponly");
    expect(setCookie.toLowerCase()).toContain("samesite=lax");
    expect(setCookie.toLowerCase()).toContain("path=/");

    const direct = await request.get(`${API_ORIGIN}/api/v1/health/live`, {
      headers: { Origin: "https://evil.example" },
    });
    expect(direct.status()).toBe(200);
    expect(direct.headers()["access-control-allow-origin"]).toBeUndefined();
  });

  test("E2E-PROXY-003 the proxy forwards multiple independent Set-Cookie headers", async ({
    context,
  }) => {
    await setStubIdentity(context, USERS.active);

    // Walk the real OIDC flow through the Next.js proxy without following
    // redirects so each response's raw headers can be inspected.
    const start = await context.request.get("/api/v1/auth/oidc/start", {
      maxRedirects: 0,
    });
    expect(start.status()).toBe(302);
    const authorizeUrl = start.headers()["location"];
    expect(authorizeUrl, "start response did not redirect to the issuer").toBeTruthy();

    const authorize = await context.request.get(authorizeUrl, {
      maxRedirects: 0,
    });
    expect(authorize.status()).toBe(302);
    const callbackLocation = new URL(authorize.headers()["location"]);
    expect(callbackLocation.origin).toBe(ORIGIN);
    expect(callbackLocation.pathname).toBe("/api/v1/auth/oidc/callback");

    const callback = await context.request.get(
      `${callbackLocation.pathname}${callbackLocation.search}`,
      { maxRedirects: 0 },
    );
    expect(callback.status()).toBe(303);

    const cookies = setCookieHeaders(callback);
    // The API sets the new session cookie and expires the binding cookie in
    // one response. A comma-joined implementation would produce one header.
    expect(cookies).toHaveLength(2);

    const session = cookies.find((value) => value.startsWith("opspilot_session="));
    const binding = cookies.find((value) =>
      value.startsWith("opspilot_oidc_binding="),
    );
    expect(session, "session cookie was dropped").toBeDefined();
    expect(binding, "binding-clearing cookie was dropped").toBeDefined();

    expect(session).toMatch(/;\s*Path=\//i);
    expect(session).toMatch(/;\s*HttpOnly/i);
    expect(session).toMatch(/;\s*SameSite=lax/i);
    expect(binding).toMatch(/;\s*Path=\/api\/v1\/auth\/oidc/i);
    expect(binding).toMatch(/;\s*Max-Age=0/i);
    expect(binding).toMatch(/;\s*HttpOnly/i);
    expect(binding).toMatch(/;\s*SameSite=lax/i);
    // The expiry date contains a comma; it must survive as one cookie value.
    // Starlette's delete_cookie emits the deletion timestamp (now) with
    // Max-Age=0; browsers delete on either attribute.
    expect(binding).toMatch(
      /;\s*expires=[A-Za-z]{3}, \d{1,2} [A-Za-z]{3} \d{4} \d{2}:\d{2}:\d{2} GMT/i,
    );

    // No attribute bleed or comma-joining between the two cookies.
    expect(session).not.toContain("opspilot_oidc_binding");
    expect(binding).not.toContain("opspilot_session");

    // No upstream headers or authentication material leak through the proxy.
    expect(callback.headers()["access-control-allow-origin"]).toBeUndefined();
    expect(callback.headers()["authorization"]).toBeUndefined();
    expect(callback.headers()["www-authenticate"]).toBeUndefined();
    expect(await callback.text()).toBe("");
  });

  test("E2E-PROXY-003 the proxy forwards one cookie and none when the upstream sets none", async ({
    browser,
  }) => {
    const anonymous = await browser.newContext();
    try {
      const session = await anonymous.request.get(
        `${ORIGIN}/api/v1/auth/session`,
      );
      expect(session.status()).toBe(200);
      expect(setCookieHeaders(session)).toEqual([]);
    } finally {
      await anonymous.close();
    }

    const context = await browser.newContext();
    try {
      await setStubIdentity(context, USERS.active);
      const start = await context.request.get(
        `${ORIGIN}/api/v1/auth/oidc/start`,
        { maxRedirects: 0 },
      );
      expect(start.status()).toBe(302);

      const cookies = setCookieHeaders(start);
      expect(cookies).toHaveLength(1);
      expect(cookies[0]).toContain("opspilot_oidc_binding=");
      expect(cookies[0]).toMatch(/;\s*Path=\/api\/v1\/auth\/oidc/i);
      expect(cookies[0]).toMatch(/;\s*HttpOnly/i);
      expect(cookies[0]).toMatch(/;\s*SameSite=lax/i);
    } finally {
      await context.close();
    }
  });

  test("E2E-ERROR-001 session lookup failure shows a safe retry state and recovers", async ({
    page,
  }) => {
    await page.route("**/api/v1/auth/session", (route) => route.abort());
    await page.goto("/");

    await expect(
      page.getByRole("heading", { name: /service temporarily unavailable/i }),
    ).toBeVisible();
    await expect(page.getByRole("button", { name: /try again/i })).toBeVisible();
    await expect(page.getByText("E2E Organisation A")).toHaveCount(0);

    await page.unroute("**/api/v1/auth/session");
    await page.getByRole("button", { name: /try again/i }).click();
    await expect(
      page.getByRole("link", { name: /continue to sign in/i }),
    ).toBeVisible();
  });

  test("E2E-ERROR-002 database outage fails safely and recovers", async ({
    page,
    context,
    request,
  }) => {
    await loginAs(page, USERS.active);
    await expect(page.getByText("E2E Organisation A")).toBeVisible();

    try {
      setDatabaseRunning(false);

      await expect
        .poll(
          async () =>
            (await request.get(`${API_ORIGIN}/api/v1/health/ready`)).status(),
          { timeout: 30_000 },
        )
        .toBe(503);

      const readiness = await request.get(
        `${API_ORIGIN}/api/v1/health/ready`,
      );
      expect(readiness.status()).toBe(503);
      const readinessBody = await readiness.text();
      expect(readinessBody).not.toMatch(
        /traceback|stack trace|postgresql\+psycopg:\/\/|password=/i,
      );
      expect(JSON.parse(readinessBody)).toMatchObject({
        status: "not_ready",
        database: "unavailable",
      });

      const session = await context.request.get("/api/v1/auth/session");
      expect(session.status()).toBe(503);
      const sessionBody = await session.text();
      expect(sessionBody).not.toMatch(
        /traceback|stack trace|postgresql\+psycopg:\/\/|password=/i,
      );

      await page.reload();
      await expect(
        page.getByRole("heading", { name: /service temporarily unavailable/i }),
      ).toBeVisible();
      await expect(
        page.getByRole("button", { name: /try again/i }),
      ).toBeVisible();
      await expect(page.getByText("E2E Organisation A")).toHaveCount(0);
    } finally {
      setDatabaseRunning(true);
    }

    await expect
      .poll(
        async () =>
          (await request.get(`${API_ORIGIN}/api/v1/health/ready`)).status(),
        { timeout: 60_000 },
      )
      .toBe(200);

    await page.getByRole("button", { name: /try again/i }).click();
    await expect(
      page.getByRole("heading", { name: /your organizations/i }),
    ).toBeVisible();
    await expect(page.getByText("E2E Organisation A")).toBeVisible();
  });

  test("E2E-A11Y-001 sign-in, authenticated and empty states pass axe", async ({
    page,
  }) => {
    await page.goto("/");
    await expect(
      page.getByRole("link", { name: /continue to sign in/i }),
    ).toBeVisible();
    await expectNoSeriousA11yViolations(page);

    await loginAs(page, USERS.active);
    await expect(page.getByText("E2E Organisation A")).toBeVisible();
    await expectNoSeriousA11yViolations(page);

    await page.context().clearCookies();
    await setStubIdentity(page.context(), USERS.noMembership);
    await beginSignIn(page);
    await expect(page.getByText(/no organization access yet/i)).toBeVisible();
    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-A11Y-001 the sign-in control is keyboard operable", async ({
    page,
  }) => {
    await setStubIdentity(page.context(), USERS.active);
    await page.goto("/");
    const link = page.getByRole("link", { name: /continue to sign in/i });
    await link.focus();
    await expect(link).toBeFocused();
    await page.keyboard.press("Enter");

    await expect(
      page.getByRole("heading", { name: /your organizations/i }),
    ).toBeVisible();
  });

  test("E2E-SESSION-001 logout is idempotent at the API boundary", async ({
    page,
    context,
  }) => {
    await loginAs(page, USERS.active);
    const session = await getSession(page);
    const headers = {
      Origin: ORIGIN,
      "X-CSRF-Token": session.csrf_token as string,
    };

    expect(
      (await context.request.post("/api/v1/auth/logout", { headers })).status(),
    ).toBe(200);
    expect(await sessionCookie(context)).toBeUndefined();

    const repeat = await context.request.post("/api/v1/auth/logout", {
      headers: { Origin: ORIGIN },
    });
    expect(repeat.status()).toBe(200);
  });
});
