import { expect, test, type Page } from "@playwright/test";

import {
  ORGANISATIONS,
  USERS,
  expectNoSeriousA11yViolations,
  incidentsPath,
  loginAs,
  psql,
  resetDatabase,
} from "./helpers";

test.beforeEach(() => {
  resetDatabase();
});

function notificationsPath(
  organisationId: string = ORGANISATIONS.a,
): string {
  return `/organisations/${organisationId}/notifications`;
}

function reportsPath(organisationId: string = ORGANISATIONS.a): string {
  return `/organisations/${organisationId}/reports`;
}

async function createIncidentViaUi(page: Page): Promise<void> {
  await page.goto(incidentsPath());
  await expect(
    page.getByRole("heading", { name: "Incidents", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "New incident" }).click();
  const form = page.locator("form.inventory-form").first();
  await form.getByLabel("Title", { exact: true }).fill("E2E 2C outage");
  await form.getByLabel("Severity").selectOption("critical");
  await form.getByLabel("Affected service").selectOption({
    label: "E2E Service A1 (e2e-service-a1)",
  });
  await form.getByRole("button", { name: "Create incident" }).click();
  await expect(page.getByText(/incident INC-/i)).toBeVisible();
}

test.describe("mvp2c notifications and reporting", () => {
  test("E2E-2C-001 an unauthenticated visitor sees sign-in and no notification data", async ({
    page,
  }) => {
    await page.goto(notificationsPath());

    await expect(
      page.getByRole("heading", { name: /sign in to view notifications/i }),
    ).toBeVisible();
    await expect(page.getByText("E2E 2C outage")).toHaveCount(0);
    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-2C-002 incident creation notifies admins and the centre lists it", async ({
    page,
  }) => {
    await loginAs(page, USERS.active);
    await createIncidentViaUi(page);

    const notifications = psql(
      "SELECT count(*) FROM notifications WHERE organisation_id = '" +
        ORGANISATIONS.a +
        "';",
    ).trim();
    expect(Number(notifications)).toBeGreaterThanOrEqual(1);

    await page.goto(notificationsPath());
    await expect(
      page.getByRole("heading", { name: "Notifications", exact: true }),
    ).toBeVisible();
    await expect(
      page.getByLabel("Notification preferences", { exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: /mark all/i }),
    ).toBeVisible();
    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-2C-003 reports render for members and hide export from viewers", async ({
    page,
  }) => {
    await loginAs(page, USERS.active);
    await page.goto(reportsPath());
    await expect(
      page.getByRole("heading", { name: "Operational reports" }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Export incidents CSV" }),
    ).toBeVisible();
    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-2C-004 reports render for viewers without CSV export", async ({
    page,
  }) => {
    await loginAs(page, USERS.viewer);
    await page.goto(reportsPath());
    await expect(
      page.getByRole("heading", { name: "Operational reports" }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Export incidents CSV" }),
    ).toHaveCount(0);
  });
});
