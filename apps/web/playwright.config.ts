import { defineConfig, devices } from "@playwright/test";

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
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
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
  webServer: {
    command: "npm run dev -- --hostname 127.0.0.1 --port 3000",
    url: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    reuseExistingServer:
      !process.env.CI && process.env.E2E_REUSE_SERVER !== "0",
    timeout: 120_000,
    env: {
      OPSPILOT_API_BASE_URL:
        process.env.OPSPILOT_API_BASE_URL ?? "http://localhost:8000",
      OPSPILOT_OIDC_ISSUER:
        process.env.OPSPILOT_OIDC_ISSUER ?? "http://localhost:9000",
      NEXT_TELEMETRY_DISABLED: "1",
    },
  },
});
