import { expect, test } from "@playwright/test";

import {
  ORGANISATIONS,
  USERS,
  loginAs,
  resetDatabase,
  expectNoSeriousA11yViolations,
} from "./helpers";

test.beforeEach(() => {
  resetDatabase();
});

test("MVP3.4 owner configures an email provider and scheduled report", async ({ page }) => {
  await loginAs(page, USERS.owner);
  await page.goto(`/organisations/${ORGANISATIONS.a}/email`);

  await expect(
    page.getByRole("heading", { name: "Email administration" }),
  ).toBeVisible();

  await page.locator("#email-provider-name").fill("E2E SMTP Provider");
  await page.locator("#email-provider-type").selectOption("smtp");
  await page.locator("#email-provider-sender").fill("ops@e2e.invalid");
  await page.locator("#email-provider-sender-name").fill("E2E Ops");
  await page.locator("#email-provider-config").fill(
    JSON.stringify({ host: "smtp.example.com", port: 587 }),
  );
  await page.locator("#email-provider-credentials").fill(
    JSON.stringify({ username: "e2e-ops", password: "synthetic-password-only" }),
  );
  await page.getByRole("button", { name: "Add provider" }).click();

  await expect(page.getByText("Email provider created.")).toBeVisible();
  const provider = page.getByRole("listitem").filter({ hasText: "E2E SMTP Provider" });
  await expect(provider).toBeVisible();
  await expect(provider.getByText("configured")).toBeVisible();
  await expect(page.getByText("synthetic-password-only")).toHaveCount(0);

  await provider
    .getByLabel("New credentials JSON for E2E SMTP Provider")
    .fill(JSON.stringify({ username: "e2e-ops-rotated", password: "rotated-synthetic-only" }));
  await provider.getByRole("button", { name: "Update credentials" }).click();
  await expect(page.getByText("Provider credentials updated.")).toBeVisible();
  await expect(page.getByText("rotated-synthetic-only")).toHaveCount(0);

  await page.getByRole("tab", { name: "Scheduled reports" }).click();
  await page.locator("#report-name").fill("E2E Weekly Operations");
  await page.locator("#report-type").selectOption("operational_summary");
  await page.locator("#report-cron").fill("0 8 * * 1");
  await page.locator("#report-timezone").fill("Africa/Blantyre");
  await page.locator("#report-recipients").fill("ops@e2e.invalid");
  await page.getByRole("button", { name: "Create schedule" }).click();

  await expect(page.getByText("Scheduled report created.")).toBeVisible();
  const schedule = page.getByRole("listitem").filter({ hasText: "E2E Weekly Operations" });
  await expect(schedule).toBeVisible();
  await expect(schedule.getByText("enabled")).toBeVisible();
  await schedule.getByRole("button", { name: "Disable" }).click();
  await expect(page.getByText("Schedule disabled.")).toBeVisible();
  await expect(schedule.getByText("disabled")).toBeVisible();
  await expectNoSeriousA11yViolations(page);
});


test("owner can configure Brevo and Resend providers using API-key credentials", async ({ page }) => {
  await loginAs(page, USERS.owner);
  await page.goto(`/organisations/${ORGANISATIONS.a}/email`);
  await expect(page.getByRole("heading", { name: "Email administration" })).toBeVisible();

  for (const type of ["brevo", "resend"] as const) {
    const name = `E2E ${type} Provider`;
    await page.locator("#email-provider-name").fill(name);
    await page.locator("#email-provider-type").selectOption(type);
    await expect(page.locator("#email-provider-credentials")).toHaveAttribute("placeholder", '{"api_key":"..."}');
    await page.locator("#email-provider-sender").fill("ops@e2e.invalid");
    await page.locator("#email-provider-config").fill(JSON.stringify({ timeout_seconds: 30 }));
    await page.locator("#email-provider-credentials").fill(JSON.stringify({ api_key: `${type}-synthetic-key` }));
    await page.getByRole("button", { name: "Add provider" }).click();

    await expect(page.getByText("Email provider created.")).toBeVisible();
    const provider = page.getByRole("listitem").filter({ hasText: name });
    await expect(provider).toBeVisible();
    await expect(provider).toContainText(type);
    await expect(provider.getByText("configured")).toBeVisible();
    await expect(page.getByText(`${type}-synthetic-key`)).toHaveCount(0);
  }
});
