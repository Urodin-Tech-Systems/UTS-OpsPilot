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

test("MVP3.5 owner reviews onboarding readiness and step links", async ({ page }) => {
  await loginAs(page, USERS.owner);
  await page.goto(`/organisations/${ORGANISATIONS.a}/onboarding`);

  await expect(
    page.getByRole("heading", { name: "E2E Organisation A" }),
  ).toBeVisible();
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
  ).toHaveAttribute(
    "href",
    `/organisations/${ORGANISATIONS.a}/services`,
  );
  await expect(
    required.getByRole("link", { name: "Open email and schedules →" }),
  ).toHaveAttribute(
    "href",
    `/organisations/${ORGANISATIONS.a}/email`,
  );
  await expect(
    page.getByRole("button", { name: "Mark onboarding complete" }),
  ).toHaveCount(0);

  await page.getByRole("link", { name: "Services", exact: true }).click();
  await expect(page).toHaveURL(`/organisations/${ORGANISATIONS.a}/services`);
  await page.getByRole("link", { name: "Onboarding", exact: true }).click();
  await expect(page).toHaveURL(
    `/organisations/${ORGANISATIONS.a}/onboarding`,
  );
  await expectNoSeriousA11yViolations(page);
});

test("MVP3.5 viewer can inspect readiness without management controls", async ({ page }) => {
  await loginAs(page, USERS.viewer);
  await page.goto(`/organisations/${ORGANISATIONS.a}/onboarding`);

  await expect(
    page.getByRole("heading", { name: "E2E Organisation A" }),
  ).toBeVisible();
  await expect(page.getByText("Role: Viewer")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Mark onboarding complete" }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Reopen onboarding" }),
  ).toHaveCount(0);
});
