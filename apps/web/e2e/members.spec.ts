// P0.3 member administration against the live demo stack (demo.admin is
// organisation owner; demo.viewer has no members.read permission).
// Opt-in only, same gate as e2e/demo.spec.ts:
//   E2E_DEMO=1 E2E_NGINX_PROXY=1 E2E_BASE_URL=https://localhost:8443 \
//   E2E_IGNORE_HTTPS_ERRORS=1 npx playwright test e2e/members.spec.ts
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

test("owner manages members: list, role change round-trip, invite", async ({
  page,
}) => {
  test.skip(process.env.E2E_DEMO !== "1", "demo stack only (set E2E_DEMO=1)");
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(String(e)));

  await login(page, "demo.admin", "demo-admin-password");
  await page.goto(`/organisations/${ORG_ID}/members`);
  await expect(page.getByRole("heading", { name: "Members" })).toBeVisible({
    timeout: 30000,
  });
  await expect(page.getByText("UTS Demo Organisation")).toBeVisible();

  const membersList = page.getByRole("list", { name: "Members" });
  for (const name of ["Demo Admin", "Demo User", "Demo Viewer"]) {
    // Heading locator: manageable rows also contain a "Role for <name>"
    // label, so a bare text locator would match twice (strict mode).
    await expect(
      membersList.getByRole("heading", { name, exact: true }),
    ).toBeVisible();
  }
  await expect(membersList.getByText("You")).toBeVisible();
  console.log("MEMBERS_LIST_OK");

  const demoUser = membersList
    .getByRole("listitem")
    .filter({ hasText: "Demo User" })
    .first();
  // Scope to the definition list: the role <select> also contains a
  // "Member" <option>, which a bare text locator would match as well.
  const roleText = (label: string) =>
    demoUser.locator("dl").getByText(label, { exact: true });
  await expect(roleText("Member")).toBeVisible();

  // Role change member -> viewer, confirmed, then restored viewer -> member.
  for (const next of ["viewer", "member"] as const) {
    await demoUser.getByLabel("Role for Demo User").selectOption(next);
    await page.getByRole("button", { name: "Change role" }).click();
    await expect(
      roleText(next === "viewer" ? "Viewer" : "Member"),
    ).toBeVisible({ timeout: 15000 });
  }
  console.log("ROLE_CHANGE_ROUND_TRIP_OK");

  // Invite a new synthetic member (stays "invited"/unlinked until an
  // operator provisions the account, per the identity architecture).
  // The demo database persists between runs, so each run invites a fresh
  // synthetic identity instead of colliding with the previous run's row.
  const inviteeSuffix = Date.now().toString(36);
  await page.getByRole("button", { name: "Invite member" }).click();
  await page.getByLabel("Identity subject").fill(`demo-invitee-${inviteeSuffix}`);
  await page.getByLabel("Email").fill(`demo.invitee.${inviteeSuffix}@demo.invalid`);
  await page.getByLabel("Display name (optional)").fill("Demo Invitee");
  await page.getByLabel("Role", { exact: true }).selectOption("viewer");
  await page.getByRole("button", { name: "Send invitation" }).click();
  await expect(
    membersList.getByRole("heading", { name: "Demo Invitee", exact: true }),
  ).toBeVisible({ timeout: 15000 });
  await expect(membersList.getByText("Invited")).toBeVisible();
  console.log("MEMBER_INVITE_OK");

  console.log("CONSOLE_ERRORS:", JSON.stringify(errors));
  expect(errors).toEqual([]);
});

test("viewer without members.read is denied", async ({ page }) => {
  test.skip(process.env.E2E_DEMO !== "1", "demo stack only (set E2E_DEMO=1)");

  await login(page, "demo.viewer", "demo-viewer-password");
  await page.goto(`/organisations/${ORG_ID}/members`);
  await expect(
    page.getByRole("heading", { name: "Members are not available" }),
  ).toBeVisible({ timeout: 30000 });
});
