// P0.4 asset accountability transfers against the live demo stack
// (demo.admin is organisation owner with inventory.manage; demo.viewer
// can read inventory but cannot manage transfers).
// Opt-in only, same gate as e2e/members.spec.ts:
//   E2E_DEMO=1 E2E_NGINX_PROXY=1 E2E_BASE_URL=https://localhost:8443 \
//   E2E_IGNORE_HTTPS_ERRORS=1 npx playwright test e2e/transfers.spec.ts
//
// The demo database persists between runs, so each run transfers the
// first asset to whichever custodian is not its current one. That keeps
// the test re-runnable without resetting data.
import { expect, test, type Page } from "@playwright/test";
import { getSession } from "./helpers";

const ORG_ID = "c0000000-0000-4000-8000-000000000001";

async function login(page: Page, username: string, password: string) {
  await page.goto("/");
  await page.getByRole("link", { name: /continue to sign in/i }).click();
  await page.waitForURL(/8081.*opspilot-demo.*protocol\/openid-connect\/auth/, {
    timeout: 30000,
  });
  await page.getByLabel("Username or email", { exact: true }).fill(username);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: /sign in|log in/i }).first().click();
  await expect(
    page.getByRole("heading", { name: /your organizations/i }),
  ).toBeVisible({ timeout: 30000 });
  const session = await getSession(page);
  expect(session.authenticated).toBe(true);
}

async function openFirstAssetTransfers(page: Page) {
  await page.goto(`/organisations/${ORG_ID}/inventory`);
  await expect(
    page.getByRole("heading", { name: "UTS Demo Organisation" }),
  ).toBeVisible({ timeout: 30000 });
  await page.getByRole("tab", { name: /assets/i }).click();
  const assetsList = page.getByRole("list", { name: "Assets" });
  const assetRow = assetsList.getByRole("listitem").first();
  await expect(assetRow).toBeVisible({ timeout: 30000 });
  const assetName = (await assetRow.locator("h3").first().innerText()).trim();
  expect(assetName).not.toBe("");
  await assetRow
    .getByRole("button", { name: `View details for ${assetName}`, exact: true })
    .click();
  const assetDrawer = page.getByRole("dialog", { name: assetName });
  await expect(assetDrawer).toBeVisible();
  await assetDrawer
    .getByRole("button", { name: `Transfers for ${assetName}`, exact: true })
    .click();
  return { assetDrawer, assetName };
}

test("owner transfers asset custody: initiate then complete", async ({
  page,
}) => {
  test.skip(process.env.E2E_DEMO !== "1", "demo stack only (set E2E_DEMO=1)");
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(String(e)));

  await login(page, "demo.admin", "demo-admin-password");
  const { assetDrawer, assetName } = await openFirstAssetTransfers(page);

  const custodianHint = assetDrawer
    .locator("p")
    .filter({ hasText: "Custodian:" })
    .first();
  await expect(custodianHint).toBeVisible({ timeout: 15000 });
  const currentCustodian = (
    await custodianHint.locator("strong").innerText()
  ).trim();
  const targetCustodian =
    currentCustodian === "Demo User" ? "Demo Admin" : "Demo User";

  const transfersList = assetDrawer.getByRole("list", {
    name: `Transfers for ${assetName}`,
  });
  const pendingHeading = transfersList.getByRole("heading", {
    name: "pending",
    exact: true,
  });
  // A previous interrupted run may have left a pending transfer for
  // this asset; completing it still exercises the same workflow.
  if ((await pendingHeading.count()) === 0) {
    await assetDrawer.getByLabel("New custodian").selectOption({
      label: targetCustodian,
    });
    await assetDrawer.getByLabel("Notes (optional)").fill("E2E transfer check");
    await assetDrawer
      .getByRole("button", { name: "Review transfer", exact: true })
      .click();
    await expect(assetDrawer.getByText(/Review this transfer/)).toBeVisible({
      timeout: 15000,
    });
    await assetDrawer
      .getByRole("button", { name: "Confirm transfer", exact: true })
      .click();
    await expect(pendingHeading).toBeVisible({ timeout: 15000 });
    console.log("TRANSFER_INITIATED_OK");
  } else {
    console.log("TRANSFER_PENDING_FROM_EARLIER_RUN");
  }

  await assetDrawer
    .getByRole("button", {
      name: `Complete transfer for ${assetName}`,
      exact: true,
    })
    .click();
  await expect(
    transfersList
      .getByRole("heading", { name: "completed", exact: true })
      .first(),
  ).toBeVisible({ timeout: 15000 });
  await expect(custodianHint.locator("strong")).toHaveText(targetCustodian, {
    timeout: 15000,
  });
  // History persists across runs, so scope to the newest transfer
  // (first item) to avoid strict-mode matches on earlier completions.
  const newestTransfer = transfersList.getByRole("listitem").first();
  await expect(
    newestTransfer.getByText("Completed by", { exact: true }),
  ).toBeVisible();
  await expect(
    // "Initiated by" and "Completed by" both name Demo Admin; the
    // completed-by value is the later of the two in the record.
    newestTransfer.getByText("Demo Admin", { exact: true }).last(),
  ).toBeVisible();
  console.log("TRANSFER_COMPLETED_OK");

  console.log("CONSOLE_ERRORS:", JSON.stringify(errors));
  expect(errors).toEqual([]);
});

test("viewer can view transfers but cannot initiate or complete", async ({
  page,
}) => {
  test.skip(process.env.E2E_DEMO !== "1", "demo stack only (set E2E_DEMO=1)");

  await login(page, "demo.viewer", "demo-viewer-password");
  const { assetDrawer } = await openFirstAssetTransfers(page);

  await expect(
    assetDrawer.locator("p").filter({ hasText: "Custodian:" }).first(),
  ).toBeVisible({ timeout: 15000 });
  await expect(
    assetDrawer.getByRole("button", { name: "Initiate transfer", exact: true }),
  ).toHaveCount(0);
  await expect(
    assetDrawer.getByRole("button", { name: "Review transfer", exact: true }),
  ).toHaveCount(0);
  await expect(
    assetDrawer.getByRole("button", { name: "Confirm transfer", exact: true }),
  ).toHaveCount(0);
  await expect(
    assetDrawer.getByRole("button", { name: /complete transfer/i }),
  ).toHaveCount(0);
  await expect(
    assetDrawer.getByRole("button", { name: /cancel transfer/i }),
  ).toHaveCount(0);
  console.log("VIEWER_READ_ONLY_OK");
});
