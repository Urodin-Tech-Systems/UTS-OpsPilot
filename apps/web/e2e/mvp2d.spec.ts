import { expect, test } from "@playwright/test";

import {
  ORGANISATIONS,
  USERS,
  expectNoSeriousA11yViolations,
  loginAs,
  resetDatabase,
} from "./helpers";

test.beforeEach(() => {
  resetDatabase();
});

function integrationsPath(
  organisationId: string = ORGANISATIONS.a,
): string {
  return `/organisations/${organisationId}/integrations`;
}

test.describe("mvp2d integrations and automation", () => {
  test("E2E-2D-001 an unauthenticated visitor sees sign-in and no integration data", async ({
    page,
  }) => {
    await page.goto(integrationsPath());

    await expect(
      page.getByRole("heading", { name: /sign in to view integrations/i }),
    ).toBeVisible();
    await expect(page.getByText("Inbound E2E")).toHaveCount(0);
    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-2D-002 a member creates an inbound integration and sees the secret once", async ({
    page,
  }) => {
    await loginAs(page, USERS.active);
    await page.goto(integrationsPath());
    await expect(
      page.getByRole("heading", { name: "Integrations & automation" }),
    ).toBeVisible();

    await page.getByLabel("Name", { exact: true }).first().fill("Inbound E2E");
    await page.getByLabel("Type").selectOption("inbound_webhook");
    await page.getByRole("button", { name: "Create integration" }).click();

    await expect(page.getByText(/New secret \(shown once\)/i)).toBeVisible();
    await expect(page.getByText(/opspilot_int_/)).toBeVisible();
    await expect(page.getByText(/Inbound E2E/)).toBeVisible();
    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-2D-003 a member creates an automation rule", async ({ page }) => {
    await loginAs(page, USERS.active);
    await page.goto(integrationsPath());
    await expect(
      page.getByRole("heading", { name: "Automation rules" }),
    ).toBeVisible();

    await page.getByLabel("Name", { exact: true }).last().fill("E2E rule");
    await page.getByLabel("Trigger event").selectOption("monitoring.event");
    await page.getByLabel("Action").selectOption("notify_admins");
    await page.getByRole("button", { name: "Create rule" }).click();

    await expect(page.getByText(/E2E rule/)).toBeVisible();
  });

  test("E2E-2D-004 viewers can read but cannot create integrations or rules", async ({
    page,
  }) => {
    await loginAs(page, USERS.viewer);
    await page.goto(integrationsPath());

    await expect(
      page.getByRole("heading", { name: "Integrations & automation" }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Create integration" }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Create rule" }),
    ).toHaveCount(0);
  });
});
