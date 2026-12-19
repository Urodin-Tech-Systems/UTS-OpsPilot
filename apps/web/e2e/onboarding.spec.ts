import { expect, test } from "@playwright/test";

import {
  ORGANISATIONS,
  USERS,
  expectNoSeriousA11yViolations,
  getSession,
  loginAs,
  psql,
  resetDatabase,
  servicesPath,
} from "./helpers";

test.beforeEach(() => {
  resetDatabase();
});

async function configureMonitoringAndVerifiedEmail(page: import("@playwright/test").Page) {
  // Use the real service UI to create an active monitoring source.
  await page.goto(servicesPath(ORGANISATIONS.a));
  const service = page
    .getByRole("listitem")
    .filter({ hasText: "E2E Service A1" });
  await expect(service).toBeVisible();
  await service.getByRole("button", { name: "Details & health" }).click();

  const detail = page.locator('section[aria-labelledby="service-detail-title"]');
  await detail.getByLabel("New source label").fill("onboarding-acceptance-source");
  await detail.getByRole("button", { name: "Create ingestion source" }).click();
  await expect(page.locator("code", { hasText: "opspilot_ing_" }).first()).toBeVisible();
  await page.getByRole("button", { name: "I have saved it" }).click();

  // Create a provider through the real administration UI. The test database
  // then marks this synthetic provider verified: live provider verification
  // and actual delivery are covered by separate credentialed acceptance.
  await page.goto(`/organisations/${ORGANISATIONS.a}/email`);
  await expect(page.getByRole("heading", { name: "Email administration" })).toBeVisible();
  await page.locator("#email-provider-name").fill("E2E Onboarding SMTP");
  await page.locator("#email-provider-type").selectOption("smtp");
  await page.locator("#email-provider-sender").fill("ops@e2e.invalid");
  await page.locator("#email-provider-sender-name").fill("E2E Onboarding");
  await page.locator("#email-provider-config").fill(
    JSON.stringify({ host: "smtp.example.invalid", port: 587, use_tls: true }),
  );
  await page.locator("#email-provider-credentials").fill(
    JSON.stringify({ username: "synthetic-user", password: "synthetic-password-only" }),
  );
  await page.getByRole("button", { name: "Add provider" }).click();
  await expect(page.getByText("Email provider created.")).toBeVisible();

  const updated = psql(`
    UPDATE email_providers
       SET status = 'verified', verified_at = now(), verification_error = NULL
     WHERE organisation_id = '${ORGANISATIONS.a}'
       AND name = 'E2E Onboarding SMTP'
     RETURNING id;
  `).trim();
  expect(updated).toMatch(/^[0-9a-f-]{36}$/i);
}

test("MVP3.5 owner reviews persisted readiness and step navigation", async ({ page }) => {
  await loginAs(page, USERS.owner);
  await page.goto(`/organisations/${ORGANISATIONS.a}/onboarding`);

  await expect(page.getByRole("heading", { name: "E2E Organisation A" })).toBeVisible();
  await expect(page.getByText("CUSTOMER ONBOARDING")).toBeVisible();
  await expect(page.getByText("In progress")).toBeVisible();
  await expect(page.getByText("3 / 5")).toBeVisible();

  const required = page.getByRole("region", { name: "Required steps" });
  for (const title of [
    "Workspace profile",
    "Team and ownership",
    "Initial service",
    "Monitoring source",
    "Email delivery",
  ]) {
    await expect(required.getByRole("heading", { name: title })).toBeVisible();
  }
  await expect(required.getByText("Pending")).toHaveCount(2);
  await expect(required.getByText("Complete")).toHaveCount(3);

  await expect(
    required.getByRole("link", { name: "Open services →" }).first(),
  ).toHaveAttribute("href", `/organisations/${ORGANISATIONS.a}/services`);
  await expect(
    required.getByRole("link", { name: "Open email and schedules →" }),
  ).toHaveAttribute("href", `/organisations/${ORGANISATIONS.a}/email`);
  await expect(
    page.getByRole("button", { name: "Mark onboarding complete" }),
  ).toHaveCount(0);

  await page.getByRole("link", { name: "Services", exact: true }).click();
  await expect(page).toHaveURL(`/organisations/${ORGANISATIONS.a}/services`);
  await expect(page).toHaveTitle("Services – OpsPilot");
  await page.getByRole("link", { name: "Onboarding", exact: true }).click();
  await expect(page).toHaveURL(`/organisations/${ORGANISATIONS.a}/onboarding`);
  await expect(page.getByRole("heading", { name: "E2E Organisation A" })).toBeVisible();
  await expect(page).toHaveTitle("Onboarding – OpsPilot");
  await expectNoSeriousA11yViolations(page);
});

test("MVP3.5 owner completes, persists, detects stale readiness, reopens and audits", async ({ page }) => {
  await loginAs(page, USERS.owner);
  await configureMonitoringAndVerifiedEmail(page);

  await page.goto(`/organisations/${ORGANISATIONS.a}/onboarding`);
  await expect(page.getByText("Ready to complete")).toBeVisible();
  await expect(page.getByText("5 / 5")).toBeVisible();
  const completedBefore = Number(psql(`
    SELECT count(*) FROM audit_events
     WHERE organisation_id = '${ORGANISATIONS.a}'
       AND action = 'onboarding.completed';
  `).trim());
  const reopenedBefore = Number(psql(`
    SELECT count(*) FROM audit_events
     WHERE organisation_id = '${ORGANISATIONS.a}'
       AND action = 'onboarding.reopened';
  `).trim());

  await page.getByRole("button", { name: "Mark onboarding complete" }).click();
  await expect(page.getByText("Onboarding marked as complete.")).toBeVisible();
  await expect(page.locator(".onboarding-state-badge")).toHaveText("Complete");
  await expect(page.getByText(/Completed on/)).toBeVisible();

  // Reload proves the completion acknowledgement is persisted server-side.
  await page.reload();
  await expect(page.locator(".onboarding-state-badge")).toHaveText("Complete");
  await expect(page.getByText(/Completed on/)).toBeVisible();

  const session = await getSession(page);
  expect(session.csrf_token).toBeTruthy();
  const duplicateCompleteStatus = await page.evaluate(
    async ({ organisationId, csrf }) => {
      const response = await fetch(
        `/api/v1/organisations/${organisationId}/onboarding/complete`,
        {
          method: "POST",
          credentials: "same-origin",
          headers: { "Origin": window.location.origin, "X-CSRF-Token": csrf ?? "" },
        },
      );
      return response.status;
    },
    {
      organisationId: ORGANISATIONS.a,
      csrf: session.csrf_token,
    },
  );
  expect(duplicateCompleteStatus).toBe(200);
  expect(Number(psql(`
    SELECT count(*) FROM audit_events
     WHERE organisation_id = '${ORGANISATIONS.a}'
       AND action = 'onboarding.completed';
  `).trim())).toBe(completedBefore + 1);

  // Revoke the active monitoring source to simulate an operational
  // configuration change after completion. The status must become stale.
  psql(`
    UPDATE monitoring_sources
       SET status = 'revoked', updated_at = now()
     WHERE organisation_id = '${ORGANISATIONS.a}'
       AND label = 'onboarding-acceptance-source';
  `);
  await page.reload();
  await expect(page.locator(".onboarding-state-badge")).toHaveText("Needs attention");
  await expect(page.getByText(/Configuration has changed since completion/)).toBeVisible();

  await page.getByRole("button", { name: "Reopen onboarding" }).click();
  await expect(
    page.getByText("Onboarding reopened. You can review and complete again when ready."),
  ).toBeVisible();
  await expect(page.locator(".onboarding-state-badge")).toHaveText("In progress");
  await expect(page.getByText(/Completed on/)).toHaveCount(0);

  const reopenedSession = await getSession(page);
  const duplicateReopenStatus = await page.evaluate(
    async ({ organisationId, csrf }) => {
      const response = await fetch(
        `/api/v1/organisations/${organisationId}/onboarding/reopen`,
        {
          method: "POST",
          credentials: "same-origin",
          headers: { "Origin": window.location.origin, "X-CSRF-Token": csrf ?? "" },
        },
      );
      return response.status;
    },
    {
      organisationId: ORGANISATIONS.a,
      csrf: reopenedSession.csrf_token,
    },
  );
  expect(duplicateReopenStatus).toBe(200);
  expect(Number(psql(`
    SELECT count(*) FROM audit_events
     WHERE organisation_id = '${ORGANISATIONS.a}'
       AND action = 'onboarding.reopened';
  `).trim())).toBe(reopenedBefore + 1);
  expect(Number(psql(`
    SELECT count(*) FROM audit_events
     WHERE organisation_id = '${ORGANISATIONS.a}'
       AND action IN ('onboarding.completed', 'onboarding.reopened');
  `).trim())).toBe(completedBefore + reopenedBefore + 2);
  await expectNoSeriousA11yViolations(page);
});

test("MVP3.5 viewer and member can read onboarding but cannot manage it", async ({ page }) => {
  await loginAs(page, USERS.viewer);
  await page.goto(`/organisations/${ORGANISATIONS.a}/onboarding`);
  await expect(page.getByRole("heading", { name: "E2E Organisation A" })).toBeVisible();
  await expect(page.getByText("Role: Viewer")).toBeVisible();
  await expect(page.getByRole("button", { name: "Mark onboarding complete" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Reopen onboarding" })).toHaveCount(0);

  const viewerSession = await getSession(page);
  const viewerCompleteStatus = await page.evaluate(
    async ({ organisationId, csrf }) => {
      const response = await fetch(
        `/api/v1/organisations/${organisationId}/onboarding/complete`,
        {
          method: "POST",
          credentials: "same-origin",
          headers: { "Origin": window.location.origin, "X-CSRF-Token": csrf ?? "" },
        },
      );
      return response.status;
    },
    {
      organisationId: ORGANISATIONS.a,
      csrf: viewerSession.csrf_token,
    },
  );
  expect(viewerCompleteStatus).toBe(403);

  await page.context().clearCookies();
  await loginAs(page, USERS.active);
  await page.goto(`/organisations/${ORGANISATIONS.a}/onboarding`);
  await expect(page.getByText("Role: Member")).toBeVisible();
  await expect(page.getByRole("button", { name: "Mark onboarding complete" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Reopen onboarding" })).toHaveCount(0);
});

test("MVP3.5 users without membership and foreign-tenant members are denied", async ({ page }) => {
  await loginAs(page, USERS.noMembership);
  await page.goto(`/organisations/${ORGANISATIONS.a}/onboarding`);
  await expect(
    page.getByRole("heading", { name: "Onboarding is not available" }),
  ).toBeVisible();
  await expect(page.getByText("E2E Organisation A")).toHaveCount(0);

  await page.context().clearCookies();
  await loginAs(page, USERS.active);
  await page.goto(`/organisations/${ORGANISATIONS.b}/onboarding`);
  await expect(
    page.getByRole("heading", { name: "Onboarding is not available" }),
  ).toBeVisible();
  await expect(page.getByText("E2E Organisation B")).toHaveCount(0);
});
