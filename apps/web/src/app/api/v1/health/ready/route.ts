import { NextResponse } from "next/server";
import type { ReadinessResponse } from "@/lib/health";

export const dynamic = "force-dynamic";

const apiBaseUrl = process.env.OPSPILOT_API_BASE_URL ?? "http://localhost:8000";

export async function GET(): Promise<NextResponse<ReadinessResponse>> {
  try {
    const upstream = await fetch(`${apiBaseUrl}/api/v1/health/ready`, {
      cache: "no-store",
      signal: AbortSignal.timeout(8_000),
    });
    const body: unknown = await upstream.json();

    if (
      upstream.status === 200 &&
      typeof body === "object" && body !== null &&
      "status" in body && body.status === "ready" &&
      "database" in body && body.database === "available"
    ) {
      return NextResponse.json({ status: "ready", database: "available" }, { status: 200 });
    }

    if (
      upstream.status === 503 &&
      typeof body === "object" && body !== null &&
      "status" in body && body.status === "not_ready" &&
      "database" in body && body.database === "unavailable"
    ) {
      return NextResponse.json({ status: "not_ready", database: "unavailable" }, { status: 503 });
    }

    return NextResponse.json({ status: "unavailable", reason: "api_unreachable" }, { status: 503 });
  } catch {
    return NextResponse.json({ status: "unavailable", reason: "api_unreachable" }, { status: 503 });
  }
}
