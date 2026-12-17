import { expect, test } from "@playwright/test";
import { API_ORIGIN, ORGANISATIONS, USERS, loginAs } from "./helpers";

const ORG_ID = ORGANISATIONS.a;
const RUN_ID = new Date().toISOString().replace(/[-:.TZ]/g, "").slice(0, 14);
const SERVICE_ID = `keycloak-idp-${RUN_ID}`;
const SERVICE_NAME = `Keycloak Demo Identity ${RUN_ID}`;

test("real Keycloak service through OpsPilot: register, ingest, incident, recover", async ({ page }) => {
  test.skip(process.env.E2E_DEMO !== "1", "set E2E_DEMO=1 to run the real-system exercise");
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));

  // This is a real Keycloak service, not a mocked target. The OpsPilot test
  // tenant and login are isolated synthetic fixtures; no demo DB is touched.
  const discoveryResponse = await page.request.get("http://localhost:8081/realms/opspilot-demo/.well-known/openid-configuration");
  expect(discoveryResponse.status()).toBe(200);
  const discovery = await discoveryResponse.json() as { issuer: string; authorization_endpoint: string; token_endpoint: string; jwks_uri: string };
  expect(discovery.issuer).toBe("http://localhost:8081/realms/opspilot-demo");
  expect(discovery.authorization_endpoint).toContain("protocol/openid-connect/auth");
  expect(discovery.token_endpoint).toContain("protocol/openid-connect/token");
  expect(discovery.jwks_uri).toContain("protocol/openid-connect/certs");

  await loginAs(page, USERS.active);
  await page.goto(`/organisations/${ORG_ID}/services`);
  await expect(page.getByRole("heading", { name: "E2E Organisation A" })).toBeVisible();
  await page.getByRole("button", { name: "Register service" }).click();
  const form = page.locator("form.inventory-form").first();
  await form.getByLabel("Name", { exact: true }).fill(SERVICE_NAME);
  await form.getByLabel(/identifier/i).fill(SERVICE_ID);
  await form.getByLabel("Category", { exact: true }).fill("identity-provider");
  await form.getByLabel("Environment").selectOption("development");
  await form.getByLabel("Criticality").selectOption("high");
  const createResponsePromise = page.waitForResponse((response) => response.request().method() === "POST" && /\/api\/v1\/organisations\/[^/]+\/services$/.test(response.url()));
  await form.getByRole("button", { name: "Register service" }).click();
  const createResponse = await createResponsePromise;
  expect(createResponse.status()).toBe(201);
  const created = await createResponse.json() as { id: string; identifier: string };
  expect(created.identifier).toBe(SERVICE_ID);
  const serviceId = created.id;
  await expect(page.getByText(/service registered/i)).toBeVisible();

  const serviceRow = page.getByRole("listitem").filter({ hasText: SERVICE_NAME });
  await expect(serviceRow.getByText("Not monitored")).toBeVisible();
  await serviceRow.getByRole("button", { name: "Details & health" }).click();
  const serviceDetail = page.locator('section[aria-labelledby="service-detail-title"]');
  await expect(serviceDetail.getByText(/not yet monitored: no monitoring events/i)).toBeVisible();
  await serviceDetail.getByLabel("New source label").fill("keycloak-oidc-discovery-probe");
  await serviceDetail.getByRole("button", { name: "Create ingestion source" }).click();
  const token = (await page.locator("code", { hasText: "opspilot_ing_" }).first().textContent())?.trim();
  expect(token).toMatch(/^opspilot_ing_/);
  await page.getByRole("button", { name: "I have saved it" }).click();

  const ingestUrl = `${API_ORIGIN}/api/v1/services/${serviceId}/monitoring-events`;
  const postEvent = (sourceEventId: string, severity: "ok" | "warning" | "critical", message: string) => page.request.post(ingestUrl, {
    headers: { "X-OpsPilot-Ingestion-Token": token ?? "" },
    data: { source_event_id: sourceEventId, event_type: severity === "critical" ? "alert" : "heartbeat", severity, occurred_at: new Date().toISOString(), message },
  });

  const healthy = await postEvent("keycloak-discovery-healthy", "ok", `Keycloak OIDC discovery responded HTTP ${discoveryResponse.status()}; issuer metadata parsed successfully.`);
  expect(healthy.status()).toBe(202);
  expect((await healthy.json()).duplicate).toBe(false);
  const critical = await postEvent("keycloak-synthetic-outage-drill", "critical", "CONTROLLED TEST EVENT: simulate Keycloak OIDC endpoint unavailable; no process or container was stopped.");
  expect(critical.status()).toBe(202);
  expect((await critical.json()).duplicate).toBe(false);
  const replay = await postEvent("keycloak-synthetic-outage-drill", "critical", "Duplicate delivery replay check.");
  expect(replay.status()).toBe(202);
  expect((await replay.json()).duplicate).toBe(true);
  const denied = await page.request.post(ingestUrl, {
    headers: { "X-OpsPilot-Ingestion-Token": "opspilot_ing_invalid-test-token" },
    data: { source_event_id: "keycloak-invalid-token", event_type: "alert", severity: "critical", occurred_at: new Date().toISOString(), message: "Must be rejected" },
  });
  expect(denied.status()).toBe(401);

  await page.goto(`/organisations/${ORG_ID}/incidents`);
  await expect(page.getByRole("heading", { name: "Incidents", exact: true })).toBeVisible();
  const incidentRow = page.getByRole("listitem").filter({ hasText: `${SERVICE_NAME}: critical monitoring alert` });
  await expect(incidentRow).toBeVisible();
  await incidentRow.getByRole("button", { name: "View incident" }).click();
  const incidentDetail = page.locator('section[aria-labelledby="incident-detail-title"]');
  await expect(incidentDetail.getByText(/CONTROLLED TEST EVENT/).first()).toBeVisible();
  await incidentDetail.getByRole("button", { name: "Acknowledge" }).click();
  await expect(page.getByText("Incident acknowledged.")).toBeVisible();
  await incidentDetail.getByRole("button", { name: "Start investigation" }).click();
  await expect(page.getByText("Investigation started.")).toBeVisible();
  await incidentDetail.getByLabel("Investigation note").fill("Confirmed controlled fault injection only; Keycloak remained available and OIDC discovery returned HTTP 200.");
  await incidentDetail.getByRole("button", { name: "Add note" }).click();
  await expect(incidentDetail.getByText(/Confirmed controlled fault injection only/)).toBeVisible();
  await incidentDetail.getByLabel("Resolution summary").fill("Resolved after confirming the real Keycloak OIDC discovery endpoint remained healthy; test alert closed operationally.");
  await incidentDetail.getByRole("button", { name: "Resolve incident" }).click();
  await expect(incidentDetail.getByText("Resolved", { exact: true }).first()).toBeVisible();

  const recovered = await postEvent("keycloak-discovery-recovered", "ok", `Recovery check: Keycloak OIDC discovery again returned HTTP ${discoveryResponse.status()}.`);
  expect(recovered.status()).toBe(202);
  await page.goto(`/organisations/${ORG_ID}/services`);
  const recoveredRow = page.getByRole("listitem").filter({ hasText: SERVICE_NAME });
  await expect(recoveredRow.getByText("Healthy")).toBeVisible();
  await recoveredRow.getByRole("button", { name: "Details & health" }).click();
  const recoveredDetail = page.locator('section[aria-labelledby="service-detail-title"]');
  await expect(recoveredDetail.getByText(/Recovery check: Keycloak OIDC discovery/)).toBeVisible();

  const postDrillDiscovery = await page.request.get("http://localhost:8081/realms/opspilot-demo/.well-known/openid-configuration");
  expect(postDrillDiscovery.status()).toBe(200);
  expect(errors).toEqual([]);
  await page.screenshot({ path: "test-results/real-keycloak-opspilot-acceptance.png", fullPage: true });
  console.log(JSON.stringify({ serviceId, serviceIdentifier: SERVICE_ID, keycloakDiscoveryStatus: discoveryResponse.status(), duplicateReplayAccepted: true, invalidTokenRejected: denied.status() === 401, incidentAcknowledgedInvestigatedResolved: true, recoveredHealth: "healthy", postDrillKeycloakStatus: postDrillDiscovery.status() }, null, 2));
});
