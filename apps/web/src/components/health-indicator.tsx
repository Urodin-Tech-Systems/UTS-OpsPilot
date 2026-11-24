"use client";

import { useEffect, useState } from "react";
import { fetchReadiness, type HealthState } from "@/lib/health";

const copy: Record<HealthState["kind"], { label: string; detail: string; className: string }> = {
  loading: { label: "Checking", detail: "Checking API and database readiness", className: "checking" },
  ready: { label: "Ready", detail: "API and database are ready", className: "ready" },
  "not-ready": { label: "Not ready", detail: "API responded; database is unavailable", className: "not-ready" },
  unavailable: { label: "Unavailable", detail: "Could not reach the API", className: "unavailable" },
  unexpected: { label: "Unknown response", detail: "API returned an unexpected readiness response", className: "unavailable" },
};

export function HealthIndicator() {
  const [health, setHealth] = useState<HealthState>({ kind: "loading" });

  useEffect(() => {
    let active = true;
    const check = async () => {
      const result = await fetchReadiness();
      if (active) setHealth(result);
    };
    void check();
    const timer = window.setInterval(() => void check(), 30_000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  const current = copy[health.kind];
  return (
    <div className={`health-indicator ${current.className}`} role="status" aria-live="polite">
      <span className="health-dot" aria-hidden="true" />
      <span className="health-copy"><strong>Platform {current.label}</strong><small>{current.detail}</small></span>
    </div>
  );
}
