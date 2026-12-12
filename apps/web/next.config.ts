import type { NextConfig } from "next";

const nextConfig: NextConfig = {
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
