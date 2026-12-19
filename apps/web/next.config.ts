import path from "node:path";
import { fileURLToPath } from "node:url";
import type { NextConfig } from "next";

const appDirectory = path.dirname(fileURLToPath(import.meta.url));

const nextConfig: NextConfig = {
  // Keep standalone tracing anchored to this repository, not unrelated lockfiles
  // in the developer home directory.
  outputFileTracingRoot: path.resolve(appDirectory, "../.."),
  // Required by apps/web/Dockerfile to produce a minimal standalone server.
  // `next start` (used by the existing E2E runners) is unaffected.
  output: "standalone",
  devIndicators: false,
  // The Playwright dev server binds to 127.0.0.1 while tests navigate to
  // localhost, so Next would otherwise warn about a cross-origin dev request.
  // This setting only affects `next dev`; production origins are unchanged.
  allowedDevOrigins: ["localhost", "127.0.0.1"],
};

export default nextConfig;
