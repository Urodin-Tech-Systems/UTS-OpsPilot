import { createHmac } from "node:crypto";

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

function notificationsPath(
  organisationId: string = ORGANISATIONS.a,
): string {
  return `/organisations/${organisationId}/notifications`;
}

function reportsPath(organisationId: string = ORGANISATIONS.a): string {
  return `/organisations/${organisationId}/reports`;
}

function integrationsPath(
  organisationId: string = ORGANISATIONS.a,
): string {
  return `/organisations/${organisationId}/integrations`;
}

async function openIncidents(page: Page): Promise<void> {
  await page.goto(incidentsPath());
  await expect(
    page.getByRole("heading", { name: "Incidents", exact: true }),
  ).toBeVisible();
}

async function resolveSeededIncident(page: Page): Promise<void> {
  await openIncidents(page);
  await page
    .getByRole("listitem")
    .filter({ hasText: "E2E seeded incident" })
    .getByRole("button", { name: "View incident" })
    .click();
  const detail = page.locator('section[aria-labelledby="incident-detail-title"]');
  await detail.getByRole("button", { name: "Acknowledge" }).click();
  await expect(page.getByText("Incident acknowledged.")).toBeVisible();
  await detail
    .getByLabel("Resolution summary")
    .fill("Seeded incident resolved for MVP 2 integrated journey.");
  await detail.getByRole("button", { name: "Resolve incident" }).click();
  await expect(detail.getByText("Resolved", { exact: true }).first()).toBeVisible();
}

test.describe("mvp2 integrated operational journey", () => {
  test("E2E-2I-001 monitoring to incident to notifications/reports to integrations", async ({
    page,
  }) => {
    test.setTimeout(120_000);
    await loginAs(page, USERS.owner);
    await resolveSeededIncident(page);

    await page.goto(servicesPath());
    await expect(
      page.getByRole("heading", { name: "E2E Organisation A" }),
    ).toBeVisible();
    await page
      .getByRole("listitem")
      .filter({ hasText: "E2E Service A1" })
      .getByRole("button", { name: "Details & health" })
      .click();
    const serviceDetail = page.locator(
      'section[aria-labelledby="service-detail-title"]',
    );
    await serviceDetail.getByLabel("New source label").fill("e2e-integrated-source");
    await serviceDetail.getByRole("button", { name: "Create ingestion source" }).click();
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
          source_event_id: "e2e-integrated-evt-1",
          event_type: "alert",
          severity: "critical",
          occurred_at: new Date().toISOString(),
          message: "E2E integrated critical event",
        },
      },
    );
    expect(ingest.status()).toBe(202);

    await openIncidents(page);
    await page
      .getByRole("listitem")
      .filter({ hasText: "critical monitoring alert" })
      .getByRole("button", { name: "View incident" })
      .click();
    const detail = page.locator('section[aria-labelledby="incident-detail-title"]');
    await expect(detail.getByText(/critical monitoring alert/)).toBeVisible();
    await detail.getByRole("button", { name: "Acknowledge" }).click();
    await expect(page.getByText("Incident acknowledged.")).toBeVisible();
    await detail.getByRole("button", { name: "Start investigation" }).click();
    await expect(page.getByText("Investigation started.")).toBeVisible();
    await detail.getByLabel("Assign to").selectOption({ label: "E2E Owner" });
    await detail.getByRole("button", { name: "Save assignment" }).click();
    await expect(page.getByText("Assignment updated.")).toBeVisible();

    await page.goto(integrationsPath());
    await expect(
      page.getByRole("heading", { name: "Integrations & automation" }),
    ).toBeVisible();
    await page.getByLabel("Name", { exact: true }).first().fill("Integrated Inbound");
    await page.getByLabel("Type").selectOption("inbound_webhook");
    await page.getByRole("button", { name: "Create integration" }).click();
    await expect(page.getByText(/New secret \(shown once\)/i)).toBeVisible();
    const secret = (
      await page.locator("code", { hasText: "opspilot_int_" }).first().textContent()
    )?.trim();
    expect(secret).toBeTruthy();

    await page.getByLabel("Name", { exact: true }).first().fill("Integrated Outbound");
    await page.getByLabel("Type").selectOption("outbound_webhook");
    // Use a public IP literal so the disposable E2E container does not depend
    // on external DNS availability merely to validate outbound URL handling.
    await page.getByLabel("Destination URL").fill("https://1.1.1.1/hooks/opspilot");
    await page.getByLabel("incident.created").check();
    await page.getByLabel("monitoring.event").check();
    await page.getByLabel("integration.event").check();
    await page.getByLabel("incident.resolved").check();
    await page.getByRole("button", { name: "Create integration" }).click();
    await expect(page.getByText("Integrated Outbound")).toBeVisible();

    await page.getByLabel("Name", { exact: true }).last().fill("Integrated rule");
    await page.getByLabel("Trigger event").selectOption("monitoring.event");
    await page.getByLabel("Action").selectOption("notify_admins");
    await page.getByRole("button", { name: "Create rule" }).click();
    await expect(page.getByText(/Integrated rule/)).toBeVisible();

    const inboundPayload = {
      event_type: "monitoring.event",
      source_event_id: "e2e-integrated-inbound-1",
      severity: "critical",
      occurred_at: new Date().toISOString(),
      service_id: SERVICES.serviceActive,
      message: "E2E integrated inbound failure",
    };
    const body = JSON.stringify(inboundPayload);
    const timestamp = String(Math.floor(Date.now() / 1000));
    const signature =
      "sha256=" +
      createHmac("sha256", secret ?? "")
        .update(`${timestamp}.${body}`)
        .digest("hex");
    const headers = {
      "x-opspilot-integration-token": secret ?? "",
      "x-opspilot-signature": signature,
      "x-opspilot-timestamp": timestamp,
      "content-type": "application/json",
    };
    const inbound = await page.request.post(
      `${API_ORIGIN}/api/v1/integrations/inbound`,
      { headers, data: body },
    );
    expect(inbound.status()).toBe(202);
    const inboundJson = (await inbound.json()) as { status: string };
    expect(inboundJson.status).toBe("processed");

    const replay = await page.request.post(
      `${API_ORIGIN}/api/v1/integrations/inbound`,
      { headers, data: body },
    );
    expect(replay.status()).toBe(200);

    const executions = psql(
      "SELECT count(*) FROM automation_executions WHERE organisation_id = '" +
        ORGANISATIONS.a +
        "';",
    ).trim();
    expect(Number(executions)).toBe(1);
    const deliveries = psql(
      "SELECT count(*) FROM outbound_deliveries WHERE organisation_id = '" +
        ORGANISATIONS.a +
        "';",
    ).trim();
    expect(Number(deliveries)).toBeGreaterThanOrEqual(1);

    await openIncidents(page);
    await page
      .getByRole("listitem")
      .filter({ hasText: "critical monitoring alert" })
      .getByRole("button", { name: "View incident" })
      .click();
    const incidentDetail = page.locator(
      'section[aria-labelledby="incident-detail-title"]',
    );
    await incidentDetail
      .getByLabel("Resolution summary")
      .fill("E2E integrated incident remediated.");
    await incidentDetail.getByRole("button", { name: "Resolve incident" }).click();
    await expect(
      incidentDetail.getByText("Resolved", { exact: true }).first(),
    ).toBeVisible();
    await incidentDetail.getByRole("button", { name: "Close incident" }).click();
    await expect(
      incidentDetail.getByText("Closed", { exact: true }).first(),
    ).toBeVisible();

    await page.goto(notificationsPath());
    await expect(
      page.getByRole("heading", { name: "Notifications", exact: true }),
    ).toBeVisible();
    await expect(
      page.getByLabel("Notification preferences", { exact: true }),
    ).toBeVisible();

    await page.goto(reportsPath());
    await expect(
      page.getByRole("heading", { name: "Operational reports" }),
    ).toBeVisible();

    const audits = psql(
      "SELECT count(*) FROM audit_events WHERE organisation_id = '" +
        ORGANISATIONS.a +
        "' AND action LIKE 'incident.%';",
    ).trim();
    expect(Number(audits)).toBeGreaterThanOrEqual(5);
    await expectNoSeriousA11yViolations(page);
  });
});
