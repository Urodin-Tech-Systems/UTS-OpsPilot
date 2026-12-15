import { expect, test } from "@playwright/test";

import {
  ACCOUNTS,
  ORIGIN,
  USERS,
  beginSignIn,
  expectSignedOut,
  getSession,
  loginAs,
  psql,
  resetDatabase,
  sessionCookie,
  setStubIdentity,
} from "./helpers";

test.beforeEach(() => {
  resetDatabase();
});

test.describe("authentication and sessions", () => {
  test("E2E-AUTH-001 unauthenticated visitor sees sign-in and no protected data", async ({
    page,
    context,
  }) => {
    await page.goto("/");

    await expect(
      page.getByRole("link", { name: /continue to sign in/i }),
    ).toBeVisible();
    await expect(page.getByText("E2E Organisation A")).toHaveCount(0);

    const state = await getSession(page);
    expect(state.authenticated).toBe(false);
    expect(await sessionCookie(context)).toBeUndefined();
  });

  test("E2E-AUTH-002 successful login sets a host-only HttpOnly session cookie", async ({
    page,
    context,
  }) => {
    await loginAs(page, USERS.active);

    await expect(page.getByText("E2E Organisation A")).toBeVisible();
    const cookie = await sessionCookie(context);
    expect(cookie).toBeDefined();
    expect(cookie?.httpOnly).toBe(true);
    expect(cookie?.secure).toBe(false);
    expect(cookie?.sameSite).toBe("Lax");
    expect(cookie?.path).toBe("/");
    expect(cookie?.domain).toBe("localhost");

    const storage = await page.evaluate(() => ({
      local: Object.keys(window.localStorage),
      session: Object.keys(window.sessionStorage),
    }));
    expect(storage.local).toEqual([]);
    expect(storage.session).toEqual([]);
  });

  for (const mode of [
    "deny",
    "bad_state",
    "bad_nonce",
    "bad_issuer",
    "bad_audience",
    "expired",
    "token_error",
  ]) {
    test(`E2E-AUTH-003 failed login mode ${mode} leaves no session`, async ({
      page,
      context,
    }) => {
      await setStubIdentity(context, USERS.active, mode);
      await beginSignIn(page);

      await expect(page).toHaveURL(/auth_error=1/);
      await expectSignedOut(page);
      expect(await sessionCookie(context)).toBeUndefined();
    });
  }

  test("E2E-AUTH-003 invalid callback state is rejected without a session", async ({
    page,
    context,
  }) => {
    await page.goto("/api/v1/auth/oidc/callback?code=synthetic&state=invalid");

    await expect(page).toHaveURL(/auth_error=1/);
    await expectSignedOut(page);
    expect(await sessionCookie(context)).toBeUndefined();
  });

  test("E2E-AUTH-003 replayed callback state is rejected without a session", async ({
    page,
    browser,
  }) => {
    let callbackUrl: string | undefined;
    page.on("request", (request) => {
      if (request.url().includes("/api/v1/auth/oidc/callback")) {
        callbackUrl = request.url();
      }
    });

    await loginAs(page, USERS.active);
    expect(callbackUrl, "callback URL was not observed").toBeTruthy();

    const replayContext = await browser.newContext();
    const replayPage = await replayContext.newPage();
    await replayPage.goto(callbackUrl as string);

    await expect(replayPage).toHaveURL(/auth_error=1/);
    await expect(
      replayPage.getByRole("link", { name: /continue to sign in/i }),
    ).toBeVisible();
    expect(await sessionCookie(replayContext)).toBeUndefined();
    await replayContext.close();
  });

  test("E2E-SESSION-001 an expired session returns the signed-out state", async ({
    page,
  }) => {
    await loginAs(page, USERS.active);
    psql(
      "UPDATE auth.web_sessions SET idle_expires_at = now() - interval '1 second' WHERE revoked_at IS NULL;",
    );

    await page.reload();

    await expectSignedOut(page);
  });

  test("E2E-SESSION-002 rotation issues a new cookie and rejects the old one", async ({
    page,
    context,
    browser,
  }) => {
    await loginAs(page, USERS.active);
    const before = await sessionCookie(context);
    expect(before).toBeDefined();
    const session = await getSession(page);
    expect(session.csrf_token).toBeTruthy();

    const renewed = await context.request.post("/api/v1/auth/renew", {
      headers: {
        Origin: ORIGIN,
        "X-CSRF-Token": session.csrf_token as string,
      },
    });
    expect(renewed.status()).toBe(200);
    const renewedBody = (await renewed.json()) as { csrf_token?: string };
    expect(renewedBody.csrf_token).toBeTruthy();
    expect(renewedBody.csrf_token).not.toBe(session.csrf_token);

    const after = await sessionCookie(context);
    expect(after?.value).not.toBe(before?.value);

    const oldContext = await browser.newContext();
    await oldContext.addCookies([
      {
        name: "opspilot_session",
        value: before?.value as string,
        url: ORIGIN,
        httpOnly: true,
        secure: false,
        sameSite: "Lax",
      },
    ]);
    const oldMe = await oldContext.request.get("/api/v1/me");
    expect(oldMe.status()).toBe(401);
    await oldContext.close();

    const missingCsrf = await context.request.post("/api/v1/auth/renew", {
      headers: { Origin: ORIGIN },
    });
    expect(missingCsrf.status()).toBe(403);

    const wrongCsrf = await context.request.post("/api/v1/auth/renew", {
      headers: { Origin: ORIGIN, "X-CSRF-Token": "wrong-token" },
    });
    expect(wrongCsrf.status()).toBe(403);

    await page.reload();
    await expect(
      page.getByRole("heading", { name: /your organizations/i }),
    ).toBeVisible();
  });

  test("E2E-SESSION-003 logout clears the session and back/refresh does not restore it", async ({
    page,
    context,
  }) => {
    await loginAs(page, USERS.active);
    await page.getByRole("button", { name: /sign out/i }).click();

    await expectSignedOut(page);
    expect(await sessionCookie(context)).toBeUndefined();

    await page.goBack();
    await page.reload();
    await expectSignedOut(page);
    expect(await sessionCookie(context)).toBeUndefined();
  });

  test("E2E-SESSION-004 a disabled account is denied mid-session", async ({ page }) => {
    await loginAs(page, USERS.active);
    psql(
      `UPDATE auth.accounts SET status = 'disabled', disabled_at = now() WHERE id = '${ACCOUNTS.active}';`,
    );

    await page.reload();

    await expectSignedOut(page);
  });

  // RP-initiated logout: signing out must terminate the identity
  // provider's SSO session (the stub clears its identity cookie and
  // redirects back), not just the OpsPilot session, so the next
  // sign-in in the same browser can switch accounts.
  test("E2E-LOGOUT-001 sign out ends the provider session and switching accounts works", async ({
    page,
    context,
  }) => {
    await loginAs(page, USERS.active);
    expect((await getSession(page)).account_id).toBe(ACCOUNTS.active);

    await page.getByRole("button", { name: /sign out/i }).click();
    await expectSignedOut(page);
    expect(await sessionCookie(context)).toBeUndefined();
    const stubCookies = await context.cookies(
      process.env.OPSPILOT_OIDC_ISSUER ?? "http://localhost:9000",
    );
    expect(stubCookies.find((c) => c.name === "e2e_user")).toBeUndefined();

    await loginAs(page, USERS.viewer);
    expect((await getSession(page)).account_id).toBe(ACCOUNTS.viewer);

    await page.getByRole("button", { name: /sign out/i }).click();
    await expectSignedOut(page);

    await loginAs(page, USERS.admin);
    expect((await getSession(page)).account_id).toBe(ACCOUNTS.admin);
  });

  test("E2E-SESSION-004 a disabled identity cannot establish a session", async ({
    page,
    context,
  }) => {
    await setStubIdentity(context, USERS.disabled);
    await beginSignIn(page);

    await expect(page).toHaveURL(/auth_error=1/);
    const authAlert = page
      .getByRole("alert")
      .filter({ hasText: /we could not sign you in/i });
    await expect(authAlert).toContainText(
      /account may be disabled or not yet provisioned/i,
    );
    await expect(authAlert).toContainText(
      /contact your organization administrator/i,
    );
    await expect(
      page.getByRole("heading", { name: /your organizations/i }),
    ).toHaveCount(0);
    await expectSignedOut(page);
    expect(await sessionCookie(context)).toBeUndefined();
  });
});
