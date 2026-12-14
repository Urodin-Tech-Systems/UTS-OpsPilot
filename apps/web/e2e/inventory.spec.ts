import { expect, test, type Page } from "@playwright/test";

import {
  INVENTORY,
  ORGANISATIONS,
  ORIGIN,
  USERS,
  expectNoSeriousA11yViolations,
  getSession,
  inventoryPath,
  loginAs,
  psql,
  resetDatabase,
} from "./helpers";

test.beforeEach(() => {
  resetDatabase();
});

async function openInventory(
  page: Page,
  organisationId: string = ORGANISATIONS.a,
): Promise<void> {
  await page.goto(inventoryPath(organisationId));
  await expect(
    page.getByRole("heading", { name: "E2E Organisation A" }),
  ).toBeVisible();
}

test.describe("inventory core web experience", () => {
  test("E2E-INV-001 an unauthenticated visitor sees sign-in and no inventory data", async ({
    page,
  }) => {
    await page.goto(inventoryPath());

    await expect(
      page.getByRole("heading", { name: /sign in to view inventory/i }),
    ).toBeVisible();
    await expect(page.getByText("E2E Site A1")).toHaveCount(0);
    await expect(page.getByText("E2E Asset A1")).toHaveCount(0);
    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-INV-002 a user without membership is denied without data", async ({
    page,
  }) => {
    await loginAs(page, USERS.noMembership);
    await page.goto(inventoryPath());

    await expect(
      page.getByRole("heading", { name: /inventory is not available/i }),
    ).toBeVisible();
    await expect(page.getByText("E2E Site A1")).toHaveCount(0);
  });

  test("E2E-INV-002 a forged foreign organisation URL is denied without data", async ({
    page,
  }) => {
    await loginAs(page, USERS.active);
    await page.goto(inventoryPath(ORGANISATIONS.b));

    await expect(
      page.getByRole("heading", { name: /inventory is not available/i }),
    ).toBeVisible();
    await expect(page.getByText("E2E Site B1")).toHaveCount(0);
  });

  test("E2E-INV-003 a viewer sees read-only inventory", async ({ page }) => {
    await loginAs(page, USERS.viewer);
    await openInventory(page);

    await expect(page.getByText(/role:\s*viewer/i)).toBeVisible();
    const sitesList = page.getByRole("list", { name: "Sites" });
    await expect(sitesList.getByText("E2E Site A1")).toBeVisible();
    await expect(page.getByRole("button", { name: "Add site" })).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Edit E2E Site A1" }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Archive E2E Site A1" }),
    ).toHaveCount(0);

    await page.getByRole("tab", { name: "Assets" }).click();
    await expect(page.getByText("E2E Asset A1")).toBeVisible();
    await expect(page.getByRole("button", { name: "Add asset" })).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Edit E2E Asset A1" }),
    ).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: "Archive E2E Asset A1" }),
    ).toHaveCount(0);
    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-INV-004 a member can write assets but cannot manage sites", async ({
    page,
    context,
  }) => {
    await loginAs(page, USERS.active);
    await openInventory(page);

    await expect(page.getByText(/role:\s*member/i)).toBeVisible();
    await expect(page.getByRole("button", { name: "Add site" })).toHaveCount(0);

    await page.getByRole("tab", { name: "Assets" }).click();
    await page.getByRole("button", { name: "Add asset" }).click();
    await page.getByLabel("Asset name").fill("E2E Member Asset");
    await page.getByLabel("Site (optional)").selectOption({
      label: "E2E Site A1",
    });
    await page.getByRole("button", { name: "Create asset" }).click();

    await expect(page.getByText("Asset created.")).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "E2E Member Asset" }),
    ).toBeVisible();

    await page.getByRole("button", { name: "Edit E2E Member Asset" }).click();
    await page.getByLabel("Asset name").fill("E2E Member Asset Renamed");
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Asset updated.")).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "E2E Member Asset Renamed" }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Archive E2E Member Asset Renamed" }),
    ).toHaveCount(0);

    const session = await getSession(page);
    const denied = await context.request.post(
      `/api/v1/organisations/${ORGANISATIONS.a}/sites`,
      {
        headers: {
          Origin: ORIGIN,
          "X-CSRF-Token": session.csrf_token as string,
        },
        data: { name: "E2E Forbidden Site" },
      },
    );
    expect(denied.status()).toBe(403);
  });

  test("E2E-INV-005 an admin can create, edit, archive and restore sites and assets", async ({
    page,
  }) => {
    await loginAs(page, USERS.admin);
    await openInventory(page);

    await expect(page.getByText(/role:\s*admin/i)).toBeVisible();

    await page.getByRole("button", { name: "Add site" }).click();
    await page.getByLabel("Site name").fill("E2E Admin Site");
    await page.getByLabel("Address (optional)").fill("Synthetic admin address");
    await page.getByRole("button", { name: "Create site" }).click();
    await expect(page.getByText("Site created.")).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "E2E Admin Site" }),
    ).toBeVisible();

    await page.getByRole("button", { name: "Edit E2E Admin Site" }).click();
    await page.getByLabel("Site name").fill("E2E Admin Site Updated");
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Site updated.")).toBeVisible();

    const updatedSite = page
      .getByRole("listitem")
      .filter({ hasText: "E2E Admin Site Updated" });
    await updatedSite.getByRole("button", { name: /^Archive/ }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Archive site" })
      .click();
    await expect(page.getByText(/archived\.$/)).toBeVisible();
    await expect(updatedSite.getByText("Archived", { exact: true })).toBeVisible();

    await updatedSite.getByRole("button", { name: /^Restore/ }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Restore site" })
      .click();
    await expect(page.getByText(/restored\.$/)).toBeVisible();
    await expect(updatedSite.getByText("Active", { exact: true })).toBeVisible();

    await page.getByRole("tab", { name: "Assets" }).click();
    await page.getByRole("button", { name: "Add asset" }).click();
    await page.getByLabel("Asset name").fill("E2E Admin Asset");
    await page.getByLabel("Asset type").selectOption("network");
    await page.getByLabel("Site (optional)").selectOption({
      label: "E2E Admin Site Updated",
    });
    await page.getByRole("button", { name: "Create asset" }).click();
    await expect(page.getByText("Asset created.")).toBeVisible();

    const adminAsset = page
      .getByRole("listitem")
      .filter({ hasText: "E2E Admin Asset" });
    await expect(adminAsset.getByText("Active", { exact: true })).toBeVisible();
    await adminAsset.getByRole("button", { name: /^Archive/ }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Archive asset" })
      .click();
    await expect(adminAsset.getByText("Archived", { exact: true })).toBeVisible();
    await expect(adminAsset.getByRole("button", { name: /^Edit/ })).toHaveCount(0);

    await adminAsset.getByRole("button", { name: /^Restore/ }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Restore asset" })
      .click();
    await expect(adminAsset.getByText("Active", { exact: true })).toBeVisible();
  });

  test("E2E-INV-012 an owner has full inventory management", async ({ page }) => {
    await loginAs(page, USERS.owner);
    await openInventory(page);

    await expect(page.getByText(/role:\s*owner/i)).toBeVisible();
    await expect(page.getByRole("button", { name: "Add site" })).toBeVisible();

    await page.getByRole("button", { name: "Add site" }).click();
    await page.getByLabel("Site name").fill("E2E Owner Site");
    await page.getByRole("button", { name: "Create site" }).click();
    await expect(page.getByText("Site created.")).toBeVisible();

    const ownerSite = page
      .getByRole("listitem")
      .filter({ hasText: "E2E Owner Site" });
    await expect(ownerSite).toBeVisible();
    await ownerSite.getByRole("button", { name: /^Archive/ }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Archive site" })
      .click();
    await expect(ownerSite.getByText("Archived", { exact: true })).toBeVisible();
    await ownerSite.getByRole("button", { name: /^Restore/ }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Restore site" })
      .click();
    await expect(ownerSite.getByText("Active", { exact: true })).toBeVisible();

    await page.getByRole("tab", { name: "Assets" }).click();
    await expect(page.getByRole("button", { name: "Add asset" })).toBeVisible();
    await page.getByRole("button", { name: "Add asset" }).click();
    await page.getByLabel("Asset name").fill("E2E Owner Asset");
    await page.getByLabel("Site (optional)").selectOption({
      label: "E2E Owner Site",
    });
    await page.getByRole("button", { name: "Create asset" }).click();
    await expect(page.getByText("Asset created.")).toBeVisible();

    const ownerAsset = page
      .getByRole("listitem")
      .filter({ hasText: "E2E Owner Asset" });
    await ownerAsset.getByRole("button", { name: /^Archive/ }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Archive asset" })
      .click();
    await expect(ownerAsset.getByText("Archived", { exact: true })).toBeVisible();
    await ownerAsset.getByRole("button", { name: /^Restore/ }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Restore asset" })
      .click();
    await expect(ownerAsset.getByText("Active", { exact: true })).toBeVisible();
  });

  test("E2E-INV-006 a site with active assets cannot be archived", async ({
    page,
  }) => {
    await loginAs(page, USERS.admin);
    await openInventory(page);

    await page
      .getByRole("button", { name: "Archive E2E Site A1" })
      .click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Archive site" })
      .click();

    await expect(
      page.getByRole("alert").getByText(/still has active assets/i),
    ).toBeVisible();
    const site = page
      .getByRole("listitem")
      .filter({ hasText: "E2E Site A1" });
    await expect(site.getByText("Active", { exact: true })).toBeVisible();
  });

  test("E2E-INV-007 archived records are read-only and restore explicitly", async ({
    page,
  }) => {
    await loginAs(page, USERS.admin);
    await openInventory(page);

    await page
      .getByRole("tabpanel", { name: "Sites" })
      .getByLabel("Status")
      .selectOption("archived");
    const archivedSite = page
      .getByRole("listitem")
      .filter({ hasText: "E2E Archived Site A2" });
    await expect(archivedSite).toBeVisible();
    await expect(
      archivedSite.getByRole("button", { name: /^Edit/ }),
    ).toHaveCount(0);
    await archivedSite.getByRole("button", { name: /^Restore/ }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Restore site" })
      .click();
    await expect(page.getByText("Site \"E2E Archived Site A2\" restored.")).toBeVisible();

    await page.getByRole("tab", { name: "Assets" }).click();
    const asset = page
      .getByRole("listitem")
      .filter({ hasText: "E2E Asset A1" });
    await asset.getByRole("button", { name: /^Archive/ }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Archive asset" })
      .click();
    await expect(asset.getByText("Archived", { exact: true })).toBeVisible();
    await expect(asset.getByRole("button", { name: /^Edit/ })).toHaveCount(0);

    const assetsPanel = page.getByRole("tabpanel", { name: "Assets" });
    await assetsPanel.getByLabel("Status").selectOption("active");
    await expect(
      page.getByRole("heading", { name: "E2E Asset A1" }),
    ).toHaveCount(0);
    await assetsPanel.getByLabel("Status").selectOption("all");
    await expect(
      page.getByRole("heading", { name: "E2E Asset A1" }),
    ).toBeVisible();
  });

  test("E2E-INV-008 validation and duplicate errors are shown in context", async ({
    page,
  }) => {
    await loginAs(page, USERS.admin);
    await openInventory(page);

    await page.getByRole("button", { name: "Add site" }).click();
    await page.getByRole("button", { name: "Create site" }).click();
    await expect(page.getByText("Enter a site name.")).toBeVisible();

    await page.getByLabel("Site name").fill("E2E Site A1");
    await page.getByRole("button", { name: "Create site" }).click();
    await expect(
      page.getByRole("alert").getByText(/already exists/i),
    ).toBeVisible();
    await page.getByRole("button", { name: "Cancel" }).click();

    await page.getByRole("tab", { name: "Assets" }).click();
    await page.getByRole("button", { name: "Add asset" }).click();
    await page.getByRole("button", { name: "Create asset" }).click();
    await expect(page.getByText("Enter an asset name.")).toBeVisible();

    await page.getByLabel("Asset name").fill("E2E Asset A1");
    await page.getByRole("button", { name: "Create asset" }).click();
    await expect(
      page.getByRole("alert").getByText(/already exists/i),
    ).toBeVisible();
  });

  test("E2E-INV-009 site pagination exposes the next page", async ({ page }) => {
    psql(`
      INSERT INTO sites (id, organisation_id, name, status)
      SELECT gen_random_uuid(), '${ORGANISATIONS.a}',
             'E2E Bulk Site ' || to_char(g, 'FM00'), 'active'
        FROM generate_series(1, 25) AS g;
    `);

    await loginAs(page, USERS.admin);
    await openInventory(page);

    const sitesPanel = page.getByRole("tabpanel", { name: "Sites" });
    const list = sitesPanel.getByRole("list", { name: "Sites" });
    await expect(list.getByRole("listitem")).toHaveCount(20);
    const next = sitesPanel.getByRole("button", { name: "Next" });
    await expect(next).toBeEnabled();
    await next.click();
    await expect(list.getByRole("listitem")).toHaveCount(7);
    await expect(
      sitesPanel.getByRole("button", { name: "Previous" }),
    ).toBeEnabled();
  });

  test("E2E-INV-014 asset search matches hostname and shows correct totals", async ({
    page,
  }) => {
    await loginAs(page, USERS.viewer);
    await openInventory(page);

    await page.getByRole("tab", { name: "Assets" }).click();
    const search = page.getByLabel("Search", { exact: true });
    // Case-insensitive substring match on hostname (server-side search).
    await search.fill("E2E-ASSET-A1");
    await expect(page.getByText("E2E Asset A1")).toBeVisible();
    await expect(page.getByText(/of 1 asset/)).toBeVisible();

    await search.fill("no-such-asset-xyz");
    await expect(page.getByText("No assets match your search")).toBeVisible();
    await page.getByRole("button", { name: "Clear search" }).first().click();
    await expect(page.getByText("E2E Asset A1")).toBeVisible();
  });

  test("E2E-INV-010 inventory tabs are keyboard operable and accessible", async ({
    page,
  }) => {
    await loginAs(page, USERS.viewer);
    await openInventory(page);

    const sitesTab = page.getByRole("tab", { name: "Sites" });
    const assetsTab = page.getByRole("tab", { name: "Assets" });
    await sitesTab.focus();
    await page.keyboard.press("ArrowRight");
    await expect(assetsTab).toBeFocused();
    await expect(assetsTab).toHaveAttribute("aria-selected", "true");
    await expect(
      page.getByRole("tabpanel", { name: "Assets" }),
    ).toBeVisible();
    await page.keyboard.press("Home");
    await expect(sitesTab).toBeFocused();
    await expect(sitesTab).toHaveAttribute("aria-selected", "true");

    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-INV-013 mobile inventory layout and accessibility", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await loginAs(page, USERS.owner);
    await openInventory(page);

    await expect(page.getByRole("list", { name: "Sites" })).toBeVisible();
    const hasNoHorizontalOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth + 1,
    );
    expect(hasNoHorizontalOverflow).toBe(true);
    await expectNoSeriousA11yViolations(page);

    await page.getByRole("button", { name: "Add site" }).click();
    await expect(page.getByRole("heading", { name: "Add site" })).toBeVisible();
    await expectNoSeriousA11yViolations(page);
    await page.getByRole("button", { name: "Cancel" }).click();

    await page.getByRole("tab", { name: "Assets" }).click();
    await expect(page.getByRole("list", { name: "Assets" })).toBeVisible();
    await expectNoSeriousA11yViolations(page);
  });

  test("E2E-INV-011 unsafe inventory requests require Origin and CSRF", async ({
    page,
    context,
  }) => {
    await loginAs(page, USERS.admin);
    await openInventory(page);
    const session = await getSession(page);

    const missingCsrf = await context.request.post(
      `/api/v1/organisations/${ORGANISATIONS.a}/sites`,
      { headers: { Origin: ORIGIN }, data: { name: "E2E No CSRF" } },
    );
    expect(missingCsrf.status()).toBe(403);

    const wrongOrigin = await context.request.post(
      `/api/v1/organisations/${ORGANISATIONS.a}/sites`,
      {
        headers: {
          Origin: "https://evil.example",
          "X-CSRF-Token": session.csrf_token as string,
        },
        data: { name: "E2E Wrong Origin" },
      },
    );
    expect(wrongOrigin.status()).toBe(403);

    const accepted = await context.request.post(
      `/api/v1/organisations/${ORGANISATIONS.a}/sites`,
      {
        headers: {
          Origin: ORIGIN,
          "X-CSRF-Token": session.csrf_token as string,
        },
        data: { name: "E2E CSRF Accepted" },
      },
    );
    expect(accepted.status()).toBe(201);

    const noCsrfPatch = await context.request.patch(
      `/api/v1/organisations/${ORGANISATIONS.a}/sites/${INVENTORY.siteActive}`,
      { headers: { Origin: ORIGIN }, data: { address: "Synthetic" } },
    );
    expect(noCsrfPatch.status()).toBe(403);
  });
});
