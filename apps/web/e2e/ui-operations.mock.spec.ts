import { expect, test, type Page } from "@playwright/test";

const ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const SERVICE_ID = "a3000000-0000-4000-8000-000000000001";
const INCIDENT_ID = "a4000000-0000-4000-8000-000000000001";

const access = {
  organisation_id: ORG,
  name: "UTS Demo Operations",
  slug: "uts-demo",
  role: "owner",
  permissions: [
    "services.read", "services.write", "services.manage",
    "incidents.read", "incidents.write", "incidents.manage",
  ],
};

const service = {
  id: SERVICE_ID,
  organisation_id: ORG,
  identifier: "keycloak-idp",
  name: "Keycloak Identity Service",
  description: "Synthetic identity platform record.",
  category: "identity-provider",
  environment: "production",
  criticality: "high",
  owner_member_id: null,
  owner_label: null,
  primary_site_id: null,
  primary_site_name: null,
  status: "active",
  archived_at: null,
  created_at: "2026-12-19T08:00:00Z",
  updated_at: "2026-12-19T08:00:00Z",
  asset_ids: [],
  asset_count: 0,
  health_status: "unknown",
  last_severity: null,
  last_event_type: null,
  last_occurred_at: null,
  last_received_at: null,
  event_count: 0,
};

const assets = [
  {
    id: "a5000000-0000-4000-8000-000000000001",
    organisation_id: ORG,
    site_id: null,
    name: "Edge Router A",
    asset_type: "network",
    status: "active",
    hostname: "edge-a.example.test",
    serial_number: "SYNTH-001",
    archived_at: null,
    created_at: "2026-12-19T08:00:00Z",
    updated_at: "2026-12-19T08:00:00Z",
    custodian_member_id: null,
    custodian_label: null,
  },
  {
    id: "a5000000-0000-4000-8000-000000000002",
    organisation_id: ORG,
    site_id: null,
    name: "Edge Router B",
    asset_type: "network",
    status: "active",
    hostname: "edge-b.example.test",
    serial_number: "SYNTH-002",
    archived_at: null,
    created_at: "2026-12-19T08:00:00Z",
    updated_at: "2026-12-19T08:00:00Z",
    custodian_member_id: null,
    custodian_label: null,
  },
];

const incident = {
  id: INCIDENT_ID,
  organisation_id: ORG,
  reference: "INC-000001",
  title: "Synthetic Keycloak availability incident",
  description: "Controlled UI test incident.",
  severity: "high",
  status: "open",
  service_id: SERVICE_ID,
  service_identifier: service.identifier,
  service_name: service.name,
  site_id: null,
  site_name: null,
  asset_id: null,
  asset_name: null,
  source: "monitoring",
  triggering_event_id: null,
  creator_member_id: null,
  creator_label: "Monitoring system",
  assignee_member_id: null,
  assignee_label: null,
  acknowledged_at: null,
  resolved_at: null,
  resolution_summary: null,
  closed_at: null,
  created_at: "2026-12-19T08:10:00Z",
  updated_at: "2026-12-19T08:10:00Z",
  event_count: 1,
};

async function mockOperationsApi(page: Page): Promise<void> {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const json = (data: unknown, status = 200) =>
      route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify(data),
      });

    if (path === "/api/v1/auth/session") {
      return json({ authenticated: true, account_id: "synthetic-user", csrf_token: "synthetic-csrf" });
    }
    if (path === `/api/v1/organisations/${ORG}/services/access` ||
        path === `/api/v1/organisations/${ORG}/incidents/access`) {
      return json(access);
    }
    if (path === `/api/v1/organisations/${ORG}/inventory/access`) {
      return json({ ...access, permissions: ["inventory.read", "inventory.write"] });
    }
    if (path === `/api/v1/organisations/${ORG}/assets`) {
      return json({ items: assets, total: assets.length, limit: 20, offset: 0 });
    }
    if (path.startsWith(`/api/v1/organisations/${ORG}/assets/`) && path.endsWith("/transfers")) {
      return json({ items: [] });
    }
    if (path === `/api/v1/organisations/${ORG}/services`) {
      return json({ items: [service], total: 1, limit: 20, offset: 0 });
    }
    if (path === `/api/v1/organisations/${ORG}/incidents`) {
      return json({ items: [incident], total: 1, active_total: 1, high_total: 1, unassigned_total: 1, limit: 20, offset: 0 });
    }
    if (path === `/api/v1/organisations/${ORG}/services/${SERVICE_ID}/monitoring-events`) {
      return json({ items: [], limit: 20, offset: 0 });
    }
    if (path === `/api/v1/organisations/${ORG}/services/${SERVICE_ID}/ingestion-sources`) {
      return json([]);
    }
    if (path === `/api/v1/organisations/${ORG}/services/${SERVICE_ID}`) {
      return json(service);
    }
    if (path === `/api/v1/organisations/${ORG}/incidents/${INCIDENT_ID}`) {
      return json({ ...incident, activity: [], events: [] });
    }
    if (path === `/api/v1/organisations/${ORG}/sites`) {
      return json({ items: [], total: 0, limit: 100, offset: 0 });
    }
    if (path === `/api/v1/organisations/${ORG}/assets`) {
      return json({ items: [], total: 0, limit: 100, offset: 0 });
    }
    return json({ detail: "Unexpected mocked API request" }, 404);
  });
}

test("operations overview presents current service and incident state with navigation", async ({ page }) => {
  await mockOperationsApi(page);
  await page.goto(`/organisations/${ORG}/overview`);

  await expect(page.getByRole("heading", { name: "UTS Demo Operations" })).toBeVisible();
  await expect(page.getByText("Live workspace")).toBeVisible();
  await expect(page.getByText("Keycloak Identity Service", { exact: true })).toBeVisible();
  await expect(page.getByText("Not monitored")).toBeVisible();
  await expect(page.getByText(/INC-000001/)).toBeVisible();
  await expect(page.getByRole("link", { name: "Incident queue" })).toHaveAttribute(
    "href",
    `/organisations/${ORG}/incidents`,
  );
});

test("service details open in a fixed drawer instead of below the service list", async ({ page }) => {
  await mockOperationsApi(page);
  await page.goto(`/organisations/${ORG}/services`);

  const row = page.getByRole("listitem").filter({ hasText: service.name });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "Details & health" }).click();

  const drawer = page.getByRole("dialog", { name: /Keycloak Identity Service.*health.*history/i });
  await expect(drawer).toBeVisible();
  await expect(page.locator(".inventory-detail-backdrop")).toBeVisible();
  await expect(drawer.getByText(/not yet monitored: no monitoring events/i)).toBeVisible();
  expect(await page.locator(".inventory-detail-backdrop").evaluate((el) => getComputedStyle(el).position)).toBe("fixed");

  await page.keyboard.press("Escape");
  await expect(drawer).toHaveCount(0);
});

test("incident details open in a dismissible operational drawer", async ({ page }) => {
  await mockOperationsApi(page);
  await page.goto(`/organisations/${ORG}/incidents`);

  const row = page.getByRole("listitem").filter({ hasText: incident.title });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "View incident" }).click();

  const drawer = page.getByRole("dialog", { name: /INC-000001.*Synthetic Keycloak availability incident/i });
  await expect(drawer).toBeVisible();
  await expect(drawer.getByText(service.name)).toBeVisible();
  await expect(drawer.getByRole("button", { name: "Close" })).toBeVisible();

  await drawer.getByRole("button", { name: "Close" }).click();
  await expect(drawer).toHaveCount(0);
});


test("asset details and transfer history open in a drawer, not after the asset list", async ({ page }) => {
  await mockOperationsApi(page);
  await page.goto(`/organisations/${ORG}/inventory`);
  await expect(page.getByRole("heading", { name: "UTS Demo Operations" })).toBeVisible();

  await page.getByRole("tab", { name: "Assets" }).click();
  const firstAsset = page.getByRole("listitem").filter({ hasText: "Edge Router A" });
  const secondAsset = page.getByRole("listitem").filter({ hasText: "Edge Router B" });
  await expect(firstAsset).toBeVisible();
  await expect(secondAsset).toBeVisible();

  await firstAsset.getByRole("button", { name: "View details for Edge Router A" }).click();
  const drawer = page.getByRole("dialog", { name: "Edge Router A" });
  await expect(drawer).toBeVisible();
  await expect(drawer.getByText("edge-a.example.test")).toBeVisible();
  await expect(drawer.getByText("SYNTH-001")).toBeVisible();
  expect(await page.locator(".inventory-detail-backdrop").evaluate((el) => getComputedStyle(el).position)).toBe("fixed");

  await drawer.getByRole("button", { name: "Transfers for Edge Router A" }).click();
  const transferDetails = drawer.locator(".transfers-panel-body");
  await expect(transferDetails).toBeVisible();
  await expect(transferDetails.getByText("No transfers yet")).toBeVisible();

  await page.keyboard.press("Escape");
  await expect(drawer).toHaveCount(0);
});
