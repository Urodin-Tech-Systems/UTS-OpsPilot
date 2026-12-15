import { defineConfig, devices } from "@playwright/test";

const baseURL = process.env.E2E_BASE_URL ?? "http://localhost:3000";
const nginxProxyMode = process.env.E2E_NGINX_PROXY === "1";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [
    ["list"],
    ["json", { outputFile: "test-results/results.json" }],
  ],
  use: {
    baseURL,
    // Only used by the reverse-proxy integration run, which serves a
    // self-signed local certificate.
    ignoreHTTPSErrors: process.env.E2E_IGNORE_HTTPS_ERRORS === "1",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "off",
    viewport: { width: 1280, height: 800 },
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  // The Nginx integration run manages its own stack (PostgreSQL, OIDC stub,
  // API, web server and proxy), so Playwright must not start a dev server.
  webServer: nginxProxyMode
    ? undefined
    : {
        command: `npm run dev -- --hostname 127.0.0.1 --port ${process.env.E2E_WEB_PORT ?? "3000"}`,
        url: baseURL,
        reuseExistingServer:
          !process.env.CI && process.env.E2E_REUSE_SERVER !== "0",
        timeout: 120_000,
        env: {
          OPSPILOT_API_BASE_URL:
            process.env.OPSPILOT_API_BASE_URL ?? "http://localhost:8000",
          OPSPILOT_OIDC_ISSUER:
            process.env.OPSPILOT_OIDC_ISSUER ?? "http://localhost:9000",
          // The proxy compares unsafe requests with this explicit public
          // origin rather than with the internal dev-server address.
          OPSPILOT_PUBLIC_ORIGIN:
            process.env.OPSPILOT_PUBLIC_ORIGIN ?? baseURL,
          NEXT_TELEMETRY_DISABLED: "1",
        },
      },
});
