import { expect, test } from "@playwright/test";

import {
  ORGANISATIONS,
  USERS,
  getSession,
  setStubIdentity,
  psql,
  resetDatabase,
} from "./helpers";

const organisationId = ORGANISATIONS.a;
const onboardingPath = `/organisations/${organisationId}/onboarding`;
const ownerMemberId = "10000000-0000-4000-8000-000000000005";

async function loginForOnboarding(page: import("@playwright/test").Page, user: string): Promise<void> {
  let authenticated = false;
  for (let attempt = 0; attempt < 3 && !authenticated; attempt += 1) {
    await setStubIdentity(page.context(), user);
    await page.goto("/");
    const signIn = page.getByRole("link", { name: /continue to sign in/i });
    for (let wait = 0; wait < 5; wait += 1) {
      if (await signIn.isVisible().catch(() => false)) break;
      const retry = page.getByRole("button", { name: "Try again" });
      if (await retry.isVisible().catch(() => false)) await retry.click();
      else await page.waitForTimeout(500);
    }
    await expect(signIn).toBeVisible();
    await signIn.click();
    await expect(page.getByRole("heading", { name: /your organizations/i })).toBeVisible();
    authenticated = (await getSession(page)).authenticated;
    if (!authenticated) await page.context().clearCookies();
  }
  expect(authenticated, `OIDC test session was not established for ${user}`).toBe(true);
}

function seedReadyWorkspace(): void {
  // Use persisted synthetic readiness facts for a deterministic browser
  // lifecycle test. No provider credentials or outbound email are involved.
  psql(`
    INSERT INTO monitoring_sources (
      organisation_id, service_id, label, token_hash, status
    ) VALUES (
      '${organisationId}',
      'a3000000-0000-4000-8000-000000000001',
      'E2E readiness source',
      repeat('a', 64),
      'active'
    );
    INSERT INTO email_providers (
      organisation_id, name, type, status, config, credentials_enc,
      sender_name, sender_address, verified_at, created_by_member_id
    ) VALUES (
      '${organisationId}', 'E2E verified provider', 'brevo', 'verified',
      '{}'::jsonb, NULL, 'E2E Ops', 'ops@e2e.invalid', now(),
      '${ownerMemberId}'
    );
  `);
}

test.beforeEach(() => {
  resetDatabase();
});

test("owner completes onboarding, reloads persisted state, reopens it and records both audit events", async ({ page }) => {
  seedReadyWorkspace();
  await loginForOnboarding(page, USERS.owner);
  await page.goto(onboardingPath);
  const completedBefore = Number(psql(`SELECT count(*) FROM audit_events WHERE organisation_id = '${organisationId}' AND action = 'onboarding.completed';`).trim());
  const reopenedBefore = Number(psql(`SELECT count(*) FROM audit_events WHERE organisation_id = '${organisationId}' AND action = 'onboarding.reopened';`).trim());

  await expect(page.getByText("Ready to complete", { exact: true })).toBeVisible();
  await expect(page.getByText("5 / 5", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Mark onboarding complete" }).click();
  await expect(page.getByText("Onboarding marked as complete.")).toBeVisible();
  await expect(page.getByText("Complete", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Reopen onboarding" })).toBeVisible();

  await page.reload();
  await expect(page.getByText("Complete", { exact: true }).first()).toBeVisible();
  await expect(page.getByText(/Completed on/)).toBeVisible();

  const session = await getSession(page);
  expect(session.csrf_token).toBeTruthy();
  const repeatCompletion = await page.evaluate(async ({ csrf, path }) => {
    const response = await fetch(path, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRF-Token": csrf, Accept: "application/json" },
    });
    return response.status;
  }, { csrf: session.csrf_token ?? "", path: `/api/v1/organisations/${organisationId}/onboarding/complete` });
  expect(repeatCompletion).toBe(200);
  expect(Number(psql(`SELECT count(*) FROM audit_events WHERE organisation_id = '${organisationId}' AND action = 'onboarding.completed';`).trim())).toBe(completedBefore + 1);

  await page.getByRole("button", { name: "Reopen onboarding" }).click();
  await expect(page.getByText("Onboarding reopened.")).toBeVisible();
  await expect(page.getByText("Ready to complete", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Mark onboarding complete" })).toBeVisible();
  await page.reload();
  await expect(page.getByText("Ready to complete", { exact: true })).toBeVisible();

  expect(Number(psql(`SELECT count(*) FROM audit_events WHERE organisation_id = '${organisationId}' AND action = 'onboarding.completed';`).trim())).toBe(completedBefore + 1);
  expect(Number(psql(`SELECT count(*) FROM audit_events WHERE organisation_id = '${organisationId}' AND action = 'onboarding.reopened';`).trim())).toBe(reopenedBefore + 1);
});

test("owner cannot complete onboarding while monitoring and email requirements are pending", async ({ page }) => {
  await loginForOnboarding(page, USERS.owner);
  await page.goto(onboardingPath);

  await expect(page.getByText("In progress", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Mark onboarding complete" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Monitoring source" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Email delivery" })).toBeVisible();
});

test("a readiness change after completion is surfaced as needs attention", async ({ page }) => {
  seedReadyWorkspace();
  await loginForOnboarding(page, USERS.owner);
  await page.goto(onboardingPath);
  await page.getByRole("button", { name: "Mark onboarding complete" }).click();
  await expect(page.getByRole("button", { name: "Reopen onboarding" })).toBeVisible();

  psql(`DELETE FROM monitoring_sources WHERE organisation_id = '${organisationId}' AND label = 'E2E readiness source';`);
  await page.reload();

  await expect(page.getByText("Needs attention", { exact: true })).toBeVisible();
  await expect(page.getByText("Configuration has changed since completion")).toBeVisible();
  await expect(page.getByRole("button", { name: "reopen onboarding" })).toBeVisible();
  await page.getByRole("button", { name: "reopen onboarding" }).click();
  await expect(page.getByText("Onboarding reopened.")).toBeVisible();
  await expect(page.getByText("In progress", { exact: true })).toBeVisible();
});

test("admin and viewer can inspect readiness but cannot manage onboarding lifecycle", async ({ page }) => {
  seedReadyWorkspace();
  await loginForOnboarding(page, USERS.admin);
  await page.goto(onboardingPath);
  await expect(page.getByText("Role: Admin")).toBeVisible();
  await expect(page.getByText("Ready to complete", { exact: true })).toBeVisible();
  await expect(page.getByText("All required steps are complete. An organisation owner can mark onboarding as complete.")).toBeVisible();
  // organisation.manage is intentionally owner-only in the permission matrix.
  await expect(page.getByRole("button", { name: "Mark onboarding complete" })).toHaveCount(0);

  await page.context().clearCookies();
  await loginForOnboarding(page, USERS.viewer);
  await page.goto(onboardingPath);
  await expect(page.getByText("Role: Viewer")).toBeVisible();
  await expect(page.getByRole("button", { name: "Mark onboarding complete" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Reopen onboarding" })).toHaveCount(0);
});

test("users without membership and members of another tenant are denied", async ({ page }) => {
  await loginForOnboarding(page, USERS.noMembership);
  await page.goto(onboardingPath);
  await expect(page.getByRole("heading", { name: "Onboarding is not available" })).toBeVisible();

  await page.context().clearCookies();
  await loginForOnboarding(page, USERS.active);
  await page.goto(`/organisations/${ORGANISATIONS.b}/onboarding`);
  await expect(page.getByRole("heading", { name: "Onboarding is not available" })).toBeVisible();
});
