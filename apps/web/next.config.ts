import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  devIndicators: false,
  // The Playwright dev server binds to 127.0.0.1 while tests navigate to
  // localhost, so Next would otherwise warn about a cross-origin dev request.
  // This setting only affects `next dev`; production origins are unchanged.
  allowedDevOrigins: ["localhost", "127.0.0.1"],
};

export default nextConfig;
