// P0.5 audit viewer, dashboard and CSV export against the live demo stack
// (demo.admin is organisation owner with audit.read; demo.viewer lacks it).
// Opt-in only, same gate as e2e/transfers.spec.ts:
//   E2E_DEMO=1 E2E_NGINX_PROXY=1 E2E_BASE_URL=https://localhost:8443 \
//   E2E_IGNORE_HTTPS_ERRORS=1 npx playwright test e2e/audit.spec.ts
//
// The demo seed inserts inventory rows directly in SQL, so a fresh demo
// database has no audit events until a workflow runs through the API.
// This spec therefore first performs a member role round-trip through
// the members UI (which records member.updated audit events), then
// verifies those events in the audit viewer. Re-runnable: the round-trip
// restores the member's original role.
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

test("owner sees audit summary, filters events and downloads CSV export", async ({
  page,
}) => {
  test.skip(process.env.E2E_DEMO !== "1", "demo stack only (set E2E_DEMO=1)");
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(String(e)));

  await login(page, "demo.admin", "demo-admin-password");

  // Generate real audit events through the members workflow.
  await page.goto(`/organisations/${ORG_ID}/members`);
  await expect(page.getByRole("heading", { name: "Members" })).toBeVisible({
    timeout: 30000,
  });
  const membersList = page.getByRole("list", { name: "Members" });
  const demoUser = membersList
    .getByRole("listitem")
    .filter({ hasText: "Demo User" })
    .first();
  const roleSelect = demoUser.getByLabel("Role for Demo User");
  async function setRole(next: "member" | "viewer") {
    if ((await roleSelect.inputValue()) === next) return;
    await roleSelect.selectOption(next);
    await page.getByRole("button", { name: "Change role" }).click();
    await expect(roleSelect).toHaveValue(next, { timeout: 15000 });
  }
  // Normalise to member first (the seeded role, and the state the members
  // spec assumes), then round-trip member -> viewer -> member so two
  // member.updated audit events are recorded and the role ends restored.
  await setRole("member");
  await setRole("viewer");
  await setRole("member");
  console.log("AUDIT_SEED_EVENT_OK");

  await page.goto(`/organisations/${ORG_ID}/audit`);

  await expect(
    page.getByRole("heading", { name: "Audit activity summary" }),
  ).toBeVisible({ timeout: 30000 });
  await expect(page.getByText("Total events", { exact: true })).toBeVisible();
  await expect(page.getByText("Most common actions")).toBeVisible();

  const eventsList = page.getByRole("list", { name: "Audit events" });
  await expect(eventsList.getByRole("listitem").first()).toBeVisible({
    timeout: 30000,
  });
  console.log("AUDIT_EVENTS_VISIBLE_OK");

  // The round-trip above records member.updated events; filtering by
  // that action must show only matching rows.
  await page.getByLabel("Action").fill("member.updated");
  await page.getByRole("button", { name: "Apply filters", exact: true }).click();
  await expect(eventsList.getByRole("listitem").first()).toBeVisible({
    timeout: 30000,
  });
  await expect(
    eventsList.getByRole("heading", { name: "member.updated" }).first(),
  ).toBeVisible();
  console.log("AUDIT_FILTER_OK");

  const downloadPromise = page.waitForEvent("download", { timeout: 30000 });
  await page.getByRole("button", { name: "Export CSV", exact: true }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("opspilot-audit-export.csv");
  const path = await download.path();
  expect(path).toBeTruthy();
  const fs = await import("fs");
  const csv = fs.readFileSync(path!, "utf8").replace(/^﻿/, "");
  const lines = csv.trim().split("\r\n");
  expect(lines[0]).toBe(
    "occurred_at,action,actor_label,actor_member_id,entity_type,entity_id,request_id,details",
  );
  expect(lines.length).toBeGreaterThan(1);
  expect(csv).toContain("member.updated");
  // Formula-injection guard: no data cell may begin with = + - @
  for (const line of lines.slice(1)) {
    expect(line).not.toMatch(/^[,"]?[=+\-@]/);
  }
  console.log("AUDIT_CSV_EXPORT_OK");

  console.log("CONSOLE_ERRORS:", JSON.stringify(errors));
  expect(errors).toEqual([]);
});

test("viewer without audit.read sees the denied state and no events", async ({
  page,
}) => {
  test.skip(process.env.E2E_DEMO !== "1", "demo stack only (set E2E_DEMO=1)");

  await login(page, "demo.viewer", "demo-viewer-password");
  await page.goto(`/organisations/${ORG_ID}/audit`);

  await expect(
    page.getByRole("heading", { name: "Audit trail is not available" }),
  ).toBeVisible({ timeout: 30000 });
  await expect(
    page.getByRole("list", { name: "Audit events" }),
  ).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Export CSV", exact: true }),
  ).toHaveCount(0);
  console.log("AUDIT_DENIED_OK");
});
