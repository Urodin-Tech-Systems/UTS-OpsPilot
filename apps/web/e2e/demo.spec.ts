// P0.1 demonstration-environment acceptance: real Keycloak OIDC login
// against the seeded demo stack (docs/demo/DEMO-ENVIRONMENT.md). Opt-in
// only because CI runs against the OIDC stub instead:
//   E2E_DEMO=1 E2E_NGINX_PROXY=1 E2E_BASE_URL=https://localhost:8443 \
//   E2E_IGNORE_HTTPS_ERRORS=1 npx playwright test e2e/demo.spec.ts
import { expect, test } from "@playwright/test";
import { getSession } from "./helpers";

const ORG_ID = "c0000000-0000-4000-8000-000000000001";

test("P0.1 demo OIDC login and inventory workflow", async ({ page }) => {
  test.skip(process.env.E2E_DEMO !== "1", "demo stack only (set E2E_DEMO=1)");
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto("/");
  await page.getByRole("link", { name: /continue to sign in/i }).click();
  await page.waitForURL(/8081.*opspilot-demo.*protocol\/openid-connect\/auth/, { timeout: 30000 });
  console.log("KEYCLOAK_URL:", page.url().slice(0, 120));
  await page.getByLabel("Username or email", { exact: true }).fill("demo.admin");
  await page.getByLabel("Password", { exact: true }).fill("demo-admin-password");
  await page.getByRole("button", { name: /sign in|log in/i }).first().click();
  await expect(page.getByRole("heading", { name: /your organizations/i })).toBeVisible({ timeout: 30000 });
  const session = await getSession(page);
  console.log("SESSION:", JSON.stringify(session));
  expect(session.authenticated).toBe(true);
  await expect(page.getByText("UTS Demo Organisation")).toBeVisible();
  await page.goto(`/organisations/${ORG_ID}/inventory`);
  await expect(page.getByRole("heading", { name: "UTS Demo Organisation" })).toBeVisible();
  await expect(page.getByText(/role:\s*owner/i)).toBeVisible();
  const sitesList = page.getByRole("list", { name: "Sites" });
  for (const s of ["Demo HQ", "Lilongwe Office", "Primary Data Centre"]) {
    await expect(sitesList.getByText(s)).toBeVisible();
  }
  console.log("SITES_OK");
  await page.getByRole("tab", { name: "Assets" }).click();
  await expect(page.getByText("Core Server 01")).toBeVisible();
  const assetsPanel = page.getByRole("tabpanel", { name: "Assets" });
  const assetsList = assetsPanel.getByRole("list", { name: "Assets" });
  await expect(assetsList.getByRole("listitem")).toHaveCount(20);
  await expect(
    page.getByText("Showing 1\u201320 of 25 assets (page 1 of 2)."),
  ).toBeVisible();
  await assetsPanel.getByRole("button", { name: "Next" }).click();
  await expect(assetsList.getByRole("listitem")).toHaveCount(5);
  await expect(
    page.getByText("Showing 21\u201325 of 25 assets (page 2 of 2)."),
  ).toBeVisible();
  await expect(page.getByText("Workstation 01")).toBeVisible();
  console.log("ASSETS_TOTAL_25_VIA_PAGINATION");
  await assetsPanel.getByRole("button", { name: "Previous" }).click();
  await expect(assetsList.getByRole("listitem")).toHaveCount(20);
  // Server-side search by serial number narrows to a single asset.
  await assetsPanel.getByLabel("Search", { exact: true }).fill("DEMO-SRV-001");
  await expect(assetsList.getByRole("listitem")).toHaveCount(1);
  await expect(page.getByText(/of 1 asset/)).toBeVisible();
  console.log("SEARCH_SERIAL_OK");
  await assetsPanel.getByLabel("Search", { exact: true }).fill("");
  await expect(assetsList.getByRole("listitem")).toHaveCount(20);
  const asset = page.getByRole("listitem").filter({ hasText: "Core Server 01" }).first();
  await expect(asset.getByText(/core-srv-01\.demo\.invalid/)).toBeVisible();
  await expect(asset.getByText(/DEMO-SRV-001/)).toBeVisible();
  await asset.getByRole("button", { name: "Edit Core Server 01" }).click();
  await expect(page.getByLabel("Asset name")).toHaveValue("Core Server 01");
  await expect(page.getByLabel(/hostname/i)).toHaveValue("core-srv-01.demo.invalid");
  const body = await page.locator("body").innerText();
  console.log("ASSET_DETAIL_OK");
  console.log("CONSOLE_ERRORS:", JSON.stringify(errors));
  await page.screenshot({ path: "test-results/demo-inventory.png", fullPage: true });
  expect(body).toContain("Core Server 01");
});
