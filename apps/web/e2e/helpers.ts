import { execFileSync } from "node:child_process";
import path from "node:path";

import { expect, type BrowserContext, type Page } from "@playwright/test";

export const ORIGIN = process.env.E2E_BASE_URL ?? "http://localhost:3000";
export const API_ORIGIN =
  process.env.OPSPILOT_API_BASE_URL ?? "http://localhost:8000";
export const STUB_ORIGIN = process.env.OPSPILOT_OIDC_ISSUER ?? "http://localhost:9000";
export const DB_CONTAINER = process.env.E2E_DB_CONTAINER ?? "opspilot-e2e-db";

export const USERS = {
  active: "E2E-USER-ACTIVE",
  viewer: "E2E-USER-VIEWER",
  noMembership: "E2E-USER-NO-MEMBERSHIP",
  disabled: "E2E-USER-DISABLED",
  owner: "E2E-USER-OWNER",
  admin: "E2E-USER-ADMIN",
} as const;

export const ACCOUNTS = {
  active: "11111111-1111-4111-8111-111111111111",
  viewer: "22222222-2222-4222-8222-222222222222",
  noMembership: "33333333-3333-4333-8333-333333333333",
  disabled: "44444444-4444-4444-8444-444444444444",
  owner: "55555555-5555-4555-8555-555555555555",
  admin: "66666666-6666-4666-8666-666666666666",
} as const;

export const ORGANISATIONS = {
  a: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  b: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
} as const;

export const INVENTORY = {
  siteActive: "a1000000-0000-4000-8000-000000000001",
  siteArchived: "a1000000-0000-4000-8000-000000000002",
  assetActive: "a2000000-0000-4000-8000-000000000001",
  foreignSite: "b1000000-0000-4000-8000-000000000001",
} as const;

export const SERVICES = {
  serviceActive: "a3000000-0000-4000-8000-000000000001",
} as const;

export const INCIDENTS = {
  incidentSeeded: "a4000000-0000-4000-8000-000000000001",
} as const;

export type SessionState = {
  authenticated: boolean;
  account_id?: string;
  csrf_token?: string;
};

export function inventoryPath(
  organisationId: string = ORGANISATIONS.a,
): string {
  return `/organisations/${organisationId}/inventory`;
}

export function servicesPath(
  organisationId: string = ORGANISATIONS.a,
): string {
  return `/organisations/${organisationId}/services`;
}

export function incidentsPath(
  organisationId: string = ORGANISATIONS.a,
): string {
  return `/organisations/${organisationId}/incidents`;
}

export function psql(sql: string): string {
  return execFileSync(
    "docker",
    [
      "exec",
      "-i",
      DB_CONTAINER,
      "psql",
      "-U",
      "postgres",
      "-d",
      "opspilot",
      "-v",
      "ON_ERROR_STOP=1",
      "-q",
      "-A",
      "-t",
    ],
    { input: sql, encoding: "utf-8" },
  );
}

export function setDatabaseRunning(running: boolean): void {
  execFileSync(
    "docker",
    [running ? "start" : "stop", DB_CONTAINER],
    { encoding: "utf-8" },
  );
}

export function resetDatabase(): void {
  psql(`
    UPDATE auth.accounts
       SET status = 'active', disabled_at = NULL
     WHERE id IN (
       '${ACCOUNTS.active}', '${ACCOUNTS.viewer}', '${ACCOUNTS.noMembership}',
       '${ACCOUNTS.owner}', '${ACCOUNTS.admin}'
     );
    UPDATE auth.accounts
       SET status = 'disabled', disabled_at = now()
     WHERE id = '${ACCOUNTS.disabled}';
    UPDATE auth.web_sessions SET revoked_at = now() WHERE revoked_at IS NULL;
    DELETE FROM auth.oidc_transactions;
    DELETE FROM organisation_onboarding
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');

    -- Email and scheduled-worker rows must be cleared before provider/member
    -- fixtures are rebuilt; otherwise one spec's verified provider can make
    -- onboarding appear ready in a later test.
    DELETE FROM scheduled_report_executions
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM worker_jobs
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM scheduled_reports
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM email_delivery_attempts
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM email_outbox
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM email_routing_policies
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM email_templates
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM email_providers
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM email_branding
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM worker_heartbeats
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');

    -- Service/monitoring rows first: their composite FKs (RESTRICT) would
    -- otherwise block the asset/site cleanup below.
    DELETE FROM automation_executions
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM inbound_deliveries
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM outbound_deliveries
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM automation_rules
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM integrations
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM control.integration_token_index
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM incident_activity
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM incident_events
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM incidents
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM monitoring_events
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM service_assets
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM monitoring_sources
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM control.monitoring_token_index
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM services
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM assets
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    DELETE FROM sites
     WHERE organisation_id IN ('${ORGANISATIONS.a}', '${ORGANISATIONS.b}');
    INSERT INTO sites (id, organisation_id, name, address, status, archived_at)
    VALUES
      (
        '${INVENTORY.siteActive}', '${ORGANISATIONS.a}',
        'E2E Site A1', 'Synthetic address', 'active', NULL
      ),
      (
        '${INVENTORY.siteArchived}', '${ORGANISATIONS.a}',
        'E2E Archived Site A2', 'Synthetic archived address', 'archived', now()
      ),
      (
        '${INVENTORY.foreignSite}', '${ORGANISATIONS.b}',
        'E2E Site B1', 'Foreign synthetic address', 'active', NULL
      );
    INSERT INTO assets (
      id, organisation_id, site_id, name, asset_type, status, hostname
    )
    VALUES (
      '${INVENTORY.assetActive}', '${ORGANISATIONS.a}', '${INVENTORY.siteActive}',
      'E2E Asset A1', 'server', 'active', 'e2e-asset-a1.invalid'
    );
    INSERT INTO services (
      id, organisation_id, identifier, name, description, category,
      environment, criticality, owner_member_id, primary_site_id, status
    )
    VALUES (
      '${SERVICES.serviceActive}', '${ORGANISATIONS.a}', 'e2e-service-a1',
      'E2E Service A1', 'Synthetic seeded service', 'backend', 'production',
      'high', '10000000-0000-4000-8000-000000000001',
      '${INVENTORY.siteActive}', 'active'
    );
    INSERT INTO service_assets (organisation_id, service_id, asset_id)
    VALUES (
      '${ORGANISATIONS.a}', '${SERVICES.serviceActive}', '${INVENTORY.assetActive}'
    );
    -- Synthetic seeded incident (MVP 2B) for viewer/queue checks. The
    -- sequence is parked high so UI-created incidents never collide
    -- with the seeded INC-000001 reference.
    INSERT INTO incidents (
      id, organisation_id, reference, title, description, severity, status,
      service_id, site_id, source, creator_member_id
    )
    VALUES (
      '${INCIDENTS.incidentSeeded}', '${ORGANISATIONS.a}', 'INC-000001',
      'E2E seeded incident', 'Synthetic seeded incident', 'high', 'open',
      '${SERVICES.serviceActive}', '${INVENTORY.siteActive}', 'manual',
      '10000000-0000-4000-8000-000000000001'
    );
    SELECT setval('incidents_reference_seq', 1000);
  `);
}

export async function setStubIdentity(
  context: BrowserContext,
  user: string,
  mode = "ok",
): Promise<void> {
  await context.addCookies([
    {
      name: "e2e_user",
      value: user,
      url: STUB_ORIGIN,
      httpOnly: false,
      secure: false,
      sameSite: "Lax",
    },
    {
      name: "e2e_mode",
      value: mode,
      url: STUB_ORIGIN,
      httpOnly: false,
      secure: false,
      sameSite: "Lax",
    },
  ]);
}

export async function beginSignIn(page: Page): Promise<void> {
  await page.goto("/");
  await page.getByRole("link", { name: /continue to sign in/i }).click();
}

export async function loginAs(
  page: Page,
  user: string = USERS.active,
  mode = "ok",
): Promise<void> {
  await setStubIdentity(page.context(), user, mode);
  await beginSignIn(page);
  await expect(
    page.getByRole("heading", { name: /your organizations/i }),
  ).toBeVisible();
}

export async function getSession(page: Page): Promise<SessionState> {
  return page.evaluate(async () => {
    const response = await fetch("/api/v1/auth/session", {
      credentials: "same-origin",
      cache: "no-store",
    });
    return (await response.json()) as SessionState;
  });
}

export async function sessionCookie(context: BrowserContext) {
  const cookies = await context.cookies(ORIGIN);
  return cookies.find((cookie) => cookie.name === "opspilot_session");
}

export async function expectSignedOut(page: Page): Promise<void> {
  await expect(
    page.getByRole("link", { name: /continue to sign in/i }),
  ).toBeVisible();
  await expect(page.getByText("E2E Organisation A")).toHaveCount(0);
}

type AxeViolation = {
  id: string;
  impact: string | null;
  help: string;
  nodes: unknown[];
};

type AxeResult = {
  violations: AxeViolation[];
};

type AxeWindow = {
  axe: {
    run: (context: Document, options: object) => Promise<AxeResult>;
  };
};

export async function runAxe(page: Page): Promise<AxeViolation[]> {
  const axePath = path.join(process.cwd(), "node_modules", "axe-core", "axe.min.js");
  await page.addScriptTag({ path: axePath });
  const result = await page.evaluate(async () => {
    const axe = (window as unknown as AxeWindow).axe;
    return axe.run(document, {
      runOnly: { type: "tag", values: ["wcag2a", "wcag2aa"] },
    });
  });
  return result.violations;
}

export async function expectNoSeriousA11yViolations(page: Page): Promise<void> {
  const violations = await runAxe(page);
  const serious = violations.filter(
    (violation) => violation.impact === "serious" || violation.impact === "critical",
  );
  expect(
    serious,
    `Accessibility violations: ${JSON.stringify(
      serious.map(({ id, impact, help }) => ({ id, impact, help })),
      null,
      2,
    )}`,
  ).toEqual([]);
}
