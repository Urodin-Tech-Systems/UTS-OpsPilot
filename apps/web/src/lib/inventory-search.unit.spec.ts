import { expect, test } from "@playwright/test";

import { listAssets } from "./inventory";

const ORG = "c0000000-0000-4000-8000-000000000001";

test("listAssets sends a trimmed search parameter and preserves filters", async () => {
  const originalFetch = globalThis.fetch;
  let requestedUrl = "";
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    requestedUrl = String(input);
    return new Response(
      JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  }) as typeof fetch;
  try {
    const result = await listAssets(ORG, {
      search: "  core-switch  ",
      status: "active",
      limit: 20,
      offset: 40,
    });
    expect(result.total).toBe(0);
    const url = new URL(requestedUrl, "http://localhost:3000");
    expect(url.searchParams.get("search")).toBe("core-switch");
    expect(url.searchParams.get("status")).toBe("active");
    expect(url.searchParams.get("offset")).toBe("40");

    await listAssets(ORG, { search: "   " });
    const blank = new URL(requestedUrl, "http://localhost:3000");
    expect(blank.searchParams.has("search")).toBe(false);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
