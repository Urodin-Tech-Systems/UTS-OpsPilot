import { expect, test, type Page } from "@playwright/test";

import {
  API_ORIGIN,
  ORGANISATIONS,
  SERVICES,
  USERS,
  expectNoSeriousA11yViolations,
  incidentsPath,
  loginAs,
  psql,
  resetDatabase,
  servicesPath,
} from "./helpers";

test.beforeEach(() => {
  resetDatabase();
});

async function openIncidents(
  page: Page,
  organisationId: string = ORGANISATIONS.a,
): Promise<void> {
  await page.goto(incidentsPath(organisationId));
  await expect(
    page.getByRole("heading", { name: "Incidents", exact: true }),
  ).toBeVisible();
}

test.describe("incident management", () => {
  test("E2E-INC-001 an unauthenticated visitor sees sign-in and no incident data", async ({
    page,
  }) => {
    await page.goto(incidentsPath());

    await expect(
      page.getByRole("heading", { name: /sign in to view incidents/i }),
    ).toBeVisible();
    await expect(page.getByText("E2E seeded incident")).toHaveCount(0);
    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-INC-002 a user without membership is denied without data", async ({ page }) => {
    await loginAs(page, USERS.noMembership);
    await page.goto(incidentsPath());

    await expect(
      page.getByRole("heading", { name: /access denied/i }),
    ).toBeVisible();
    await expect(page.getByText("E2E seeded incident")).toHaveCount(0);
  });

  test("E2E-INC-003 a viewer sees the seeded incident read-only", async ({ page }) => {
    await loginAs(page, USERS.viewer);
    await openIncidents(page);

    await expect(page.getByText("E2E seeded incident")).toBeVisible();
    await expect(page.getByText(/INC-000001/)).toBeVisible();
    await expect(page.getByRole("button", { name: "New incident" })).toHaveCount(0);
    await page
      .getByRole("listitem")
      .filter({ hasText: "E2E seeded incident" })
      .getByRole("button", { name: "View incident" })
      .click();
    const detail = page.locator('section[aria-labelledby="incident-detail-title"]');
    await expect(detail).toBeVisible();
    await expect(detail).toHaveAttribute("role", "dialog");
    await expect(page.locator(".inventory-detail-backdrop")).toBeVisible();
    await expect(detail.getByText(/E2E Service A1/)).toBeVisible();
    await expect(
      detail.getByRole("button", { name: "Acknowledge" }),
    ).toHaveCount(0);
    await page.keyboard.press("Escape");
    await expect(detail).toHaveCount(0);
    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-INC-004 a member creates, acknowledges, notes and resolves an incident", async ({
    page,
  }) => {
    await loginAs(page, USERS.active);
    await openIncidents(page);

    await page.getByRole("button", { name: "New incident" }).click();
    const form = page.locator("form.inventory-form").first();
    await form.getByLabel("Title", { exact: true }).fill("E2E manual outage");
    await form.getByLabel("Severity").selectOption("critical");
    await form.getByLabel("Affected service").selectOption({
      label: "E2E Service A1 (e2e-service-a1)",
    });
    await form.getByRole("button", { name: "Create incident" }).click();

    await expect(page.getByText(/incident INC-/i)).toBeVisible();
    const detail = page.locator('section[aria-labelledby="incident-detail-title"]');
    await expect(detail).toHaveAttribute("role", "dialog");
    await expect(detail.getByText("E2E manual outage")).toBeVisible();

    await detail.getByRole("button", { name: "Acknowledge" }).click();
    await expect(
      detail.getByText("Acknowledged", { exact: true }).first(),
    ).toBeVisible();

    await detail.getByLabel("Investigation note").fill("E2E investigation note");
    await detail.getByRole("button", { name: "Add note" }).click();
    await expect(detail.getByText("E2E investigation note")).toBeVisible();

    await detail.getByLabel("Resolution summary").fill("E2E service recovered.");
    await detail.getByRole("button", { name: "Resolve incident" }).click();
    await expect(detail.getByText("Resolved", { exact: true }).first()).toBeVisible();
    await expect(detail.getByText(/E2E service recovered/).first()).toBeVisible();

    const audits = psql(
      "SELECT count(*) FROM audit_events WHERE organisation_id = '" +
        ORGANISATIONS.a +
        "' AND action LIKE 'incident.%';",
    ).trim();
    expect(Number(audits)).toBeGreaterThanOrEqual(4);
  });

  test("E2E-INC-005 a critical monitoring event auto-creates an incident", async ({ page }) => {
    await loginAs(page, USERS.active);
    // Resolve the seeded active incident first: the design keeps a single
    // active incident per service, so a critical event would otherwise
    // associate with it instead of creating a new monitoring incident.
    await openIncidents(page);
    await page
      .getByRole("listitem")
      .filter({ hasText: "E2E seeded incident" })
      .getByRole("button", { name: "View incident" })
      .click();
    const incidentsDetail = page.locator(
      'section[aria-labelledby="incident-detail-title"]',
    );
    await incidentsDetail.getByRole("button", { name: "Acknowledge" }).click();
    await expect(page.getByText("Incident acknowledged.")).toBeVisible();
    await incidentsDetail
      .getByLabel("Resolution summary")
      .fill("E2E seeded incident resolved for auto-create check.");
    await incidentsDetail.getByRole("button", { name: "Resolve incident" }).click();
    await expect(
      incidentsDetail.getByText("Resolved", { exact: true }).first(),
    ).toBeVisible();

    await page.goto(servicesPath());
    await expect(
      page.getByRole("heading", { name: "E2E Organisation A" }),
    ).toBeVisible();

    await page
      .getByRole("listitem")
      .filter({ hasText: "E2E Service A1" })
      .getByRole("button", { name: "Details & health" })
      .click();
    const detail = page.locator('section[aria-labelledby="service-detail-title"]');
    await detail.getByLabel("New source label").fill("e2e-incident-prometheus");
    await detail.getByRole("button", { name: "Create ingestion source" }).click();
    const token = (
      await page.locator("code", { hasText: "opspilot_ing_" }).first().textContent()
    )?.trim();
    expect(token).toBeTruthy();
    await page.getByRole("button", { name: "I have saved it" }).click();

    const ingest = await page.request.post(
      `${API_ORIGIN}/api/v1/services/${SERVICES.serviceActive}/monitoring-events`,
      {
        headers: { "X-OpsPilot-Ingestion-Token": token ?? "" },
        data: {
          source_event_id: "e2e-inc-evt-1",
          event_type: "alert",
          severity: "critical",
          occurred_at: new Date().toISOString(),
          message: "E2E critical incident event",
        },
      },
    );
    expect(ingest.status()).toBe(202);

    await openIncidents(page);
    await expect(
      page.getByText(/E2E Service A1: critical monitoring alert/),
    ).toBeVisible();
    await expect(page.getByText(/1 active/)).toBeVisible();

    const incidents = psql(
      "SELECT count(*) FROM incidents WHERE organisation_id = '" +
        ORGANISATIONS.a +
        "' AND source = 'monitoring';",
    ).trim();
    expect(Number(incidents)).toBe(1);
  });
});
