import { defineConfig } from "@playwright/test";

/**
 * Pure unit tests for browser-free helpers. No web server and no browser are
 * required, so these run quickly on every change.
 */
export default defineConfig({
  testDir: "./src",
  testMatch: "**/*.unit.spec.ts",
  fullyParallel: true,
  reporter: [["list"]],
});
