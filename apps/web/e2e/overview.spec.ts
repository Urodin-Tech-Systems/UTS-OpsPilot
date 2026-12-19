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

test("E2E-OPS-001 an authenticated operator lands in a live operational overview", async ({ page }) => {
  await loginAs(page, USERS.active);
  await page.goto(`/organisations/${ORGANISATIONS.a}/overview`);

  await expect(page.getByRole("heading", { name: "E2E Organisation A" })).toBeVisible();
  await expect(page.getByText("Live workspace")).toBeVisible();
  await expect(page.getByText(/auto-refresh.*15 seconds/i)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Service health" })).toBeVisible();
  await expect(page.getByText("E2E Service A1", { exact: true })).toBeVisible();
  await expect(page.getByText("Not monitored")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Active incident queue" })).toBeVisible();
  await expect(page.getByText(/INC-000001/)).toBeVisible();
  await expect(page.getByRole("link", { name: "Services" })).toHaveAttribute(
    "href",
    `/organisations/${ORGANISATIONS.a}/services`,
  );
  await expectNoSeriousA11yViolations(page);
});

test("E2E-OPS-002 an unauthenticated visitor cannot see organisation operations", async ({ page }) => {
  await page.goto(`/organisations/${ORGANISATIONS.a}/overview`);
  await expect(page.getByRole("heading", { name: /sign in to continue/i })).toBeVisible();
  await expect(page.getByText("E2E Service A1")).toHaveCount(0);
});
