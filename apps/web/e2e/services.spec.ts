import { expect, test, type Page } from "@playwright/test";

import {
  API_ORIGIN,
  INVENTORY,
  ORGANISATIONS,
  SERVICES,
  USERS,
  expectNoSeriousA11yViolations,
  loginAs,
  psql,
  resetDatabase,
  servicesPath,
} from "./helpers";

test.beforeEach(() => {
  resetDatabase();
});

async function openServices(
  page: Page,
  organisationId: string = ORGANISATIONS.a,
): Promise<void> {
  await page.goto(servicesPath(organisationId));
  await expect(
    page.getByRole("heading", { name: "E2E Organisation A" }),
  ).toBeVisible();
}

test.describe("service registry and monitoring foundation", () => {
  test("E2E-SVC-001 an unauthenticated visitor sees sign-in and no service data", async ({
    page,
  }) => {
    await page.goto(servicesPath());

    await expect(
      page.getByRole("heading", { name: /sign in to view services/i }),
    ).toBeVisible();
    await expect(page.getByText("E2E Service A1")).toHaveCount(0);
    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-SVC-002 a user without membership is denied without data", async ({
    page,
  }) => {
    await loginAs(page, USERS.noMembership);
    await page.goto(servicesPath());

    await expect(
      page.getByRole("heading", { name: /services are not available/i }),
    ).toBeVisible();
    await expect(page.getByText("E2E Service A1")).toHaveCount(0);
  });

  test("E2E-SVC-003 a forged foreign organisation URL is denied without data", async ({
    page,
  }) => {
    await loginAs(page, USERS.active);
    await page.goto(servicesPath(ORGANISATIONS.b));

    await expect(
      page.getByRole("heading", { name: /services are not available/i }),
    ).toBeVisible();
    await expect(page.getByText("E2E Service A1")).toHaveCount(0);
  });

  test("E2E-SVC-004 a viewer sees the seeded service read-only as not monitored", async ({
    page,
  }) => {
    await loginAs(page, USERS.viewer);
    await openServices(page);

    await expect(page.getByText(/role:\s*viewer/i)).toBeVisible();
    await expect(page.getByText("E2E Service A1")).toBeVisible();
    // No failure event received must not be presented as healthy.
    await expect(page.getByText("Not monitored")).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Register service" }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Register your first service" }),
    ).toHaveCount(0);

    const serviceRow = page.getByRole("listitem").filter({ hasText: "E2E Service A1" });
    await serviceRow.getByRole("button", { name: "Details & health" }).click();
    const detail = page.locator('section[aria-labelledby="service-detail-title"]');
    await expect(detail).toBeVisible();
    await expect(detail).toHaveAttribute("role", "dialog");
    await expect(page.locator(".inventory-detail-backdrop")).toBeVisible();
    await expect(page.getByText(/not yet monitored: no monitoring events/i)).toBeVisible();
    await expect(page.getByText("E2E Asset A1")).toBeVisible();
    await expect(page.getByText(/refreshes every 15 seconds/i)).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(detail).toHaveCount(0);
    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-SVC-005 ingestion without a token is rejected", async ({
    page,
  }) => {
    const response = await page.request.post(
      `${API_ORIGIN}/api/v1/services/${SERVICES.serviceActive}/monitoring-events`,
      {
        data: {
          source_event_id: "e2e-no-token-1",
          event_type: "alert",
          severity: "warning",
          occurred_at: new Date().toISOString(),
          message: "Must not be accepted",
        },
      },
    );
    expect(response.status()).toBe(401);
  });

  test("E2E-SVC-006 a member registers a service, creates a source, ingests an event and sees degraded health", async ({
    page,
  }) => {
    await loginAs(page, USERS.active);
    await openServices(page);
    await expect(page.getByText(/role:\s*member/i)).toBeVisible();

    await page.getByRole("button", { name: "Register service" }).click();
    const form = page.locator("form.inventory-form").first();
    await form.getByLabel("Name", { exact: true }).fill("E2E Payments Service");
    await form.getByLabel(/identifier/i).fill("e2e-payments");
    await form.getByLabel("Category", { exact: true }).fill("backend");
    await form.getByLabel("Environment").selectOption("production");
    await form.getByLabel("Primary site").selectOption({
      label: "E2E Site A1",
    });
    await form.getByLabel(/E2E Asset A1/).check();
    await form.getByRole("button", { name: "Register service" }).click();

    await expect(page.getByText(/service registered/i)).toBeVisible();
    const row = page
      .getByRole("listitem")
      .filter({ hasText: "E2E Payments Service" });
    await expect(row).toBeVisible();
    await expect(row.getByText("Not monitored")).toBeVisible();

    const serviceId = psql(
      "SELECT id FROM services WHERE identifier = 'e2e-payments' AND organisation_id = '" +
        ORGANISATIONS.a +
        "';",
    ).trim();
    expect(serviceId).toMatch(/^[0-9a-f-]{36}$/);
    expect(serviceId).not.toBe(SERVICES.serviceActive);

    await row.getByRole("button", { name: "Details & health" }).click();
    const detail = page.locator('section[aria-labelledby="service-detail-title"]');
    await expect(detail).toHaveAttribute("role", "dialog");
    await expect(
      detail.getByText(/not yet monitored: no monitoring events/i),
    ).toBeVisible();

    await detail.getByLabel("New source label").fill("e2e-prometheus");
    await detail
      .getByRole("button", { name: "Create ingestion source" })
      .click();
    const token = (
      await page.locator("code", { hasText: "opspilot_ing_" }).first().textContent()
    )?.trim();
    expect(token).toBeTruthy();
    await page.getByRole("button", { name: "I have saved it" }).click();

    const ingest = await page.request.post(
      `${API_ORIGIN}/api/v1/services/${serviceId}/monitoring-events`,
      {
        headers: { "X-OpsPilot-Ingestion-Token": token ?? "" },
        data: {
          source_event_id: "e2e-evt-1",
          event_type: "alert",
          severity: "warning",
          occurred_at: new Date().toISOString(),
          message: "E2E warning event",
          asset_id: INVENTORY.assetActive,
        },
      },
    );
    expect(ingest.status()).toBe(202);
    const ingestBody = (await ingest.json()) as { duplicate?: boolean };
    expect(ingestBody.duplicate).toBe(false);

    // Re-open the detail panel so health/history reload from the server.
    await detail.getByRole("button", { name: "Close" }).click();
    await page
      .getByRole("listitem")
      .filter({ hasText: "E2E Payments Service" })
      .getByRole("button", { name: "Details & health" })
      .click();
    const reopened = page.locator('section[aria-labelledby="service-detail-title"]');
    await expect(reopened.getByText("Degraded")).toBeVisible();
    await expect(reopened.getByText("E2E warning event")).toBeVisible();
    await expect(reopened.getByText(/alert · warning/)).toBeVisible();

    const audits = psql(
      "SELECT count(*) FROM audit_events WHERE organisation_id = '" +
        ORGANISATIONS.a +
        "' AND action LIKE 'service.%';",
    ).trim();
    expect(Number(audits)).toBeGreaterThanOrEqual(2);
  });
});
