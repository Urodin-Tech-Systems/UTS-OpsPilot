"use client";

/* eslint-disable @next/next/no-html-link-for-pages -- OIDC start is a server-side redirect route */

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import {
  ApiError,
  errorMessage,
  fetchIncidentsAccess,
  fetchServicesAccess,
  fetchSession,
  healthClass,
  healthLabel,
  listIncidents,
  listServices,
  type Incident,
  type Service,
} from "@/lib/inventory";

type OverviewState =
  | { status: "loading" }
  | { status: "signed-out" }
  | { status: "denied" }
  | { status: "error"; message: string }
  | {
      status: "ready";
      organisationName: string;
      role: string;
      services: Service[];
      incidents: Incident[];
      activeTotal: number;
      highTotal: number;
      unassignedTotal: number;
      serviceError: string | null;
      incidentError: string | null;
      updatedAt: Date;
    };

function formatWhen(value: string | null): string {
  if (!value) return "No event received";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function isAuthError(error: unknown, status: number): boolean {
  return error instanceof ApiError && error.status === status;
}

export function OperationsOverview({ organisationId }: { organisationId: string }) {
  const [state, setState] = useState<OverviewState>({ status: "loading" });

  const load = useCallback(async (signal?: AbortSignal) => {
    setState((previous) => previous.status === "ready" ? previous : { status: "loading" });
    try {
      const session = await fetchSession(signal);
      if (signal?.aborted) return;
      if (!session.authenticated) {
        setState({ status: "signed-out" });
        return;
      }

      const [serviceAccessResult, incidentAccessResult] = await Promise.allSettled([
        fetchServicesAccess(organisationId, signal),
        fetchIncidentsAccess(organisationId, signal),
      ]);
      if (signal?.aborted) return;

      const serviceAccess = serviceAccessResult.status === "fulfilled" ? serviceAccessResult.value : null;
      const incidentAccess = incidentAccessResult.status === "fulfilled" ? incidentAccessResult.value : null;

      if (!serviceAccess && !incidentAccess) {
        const errors = [serviceAccessResult, incidentAccessResult]
          .filter((result): result is PromiseRejectedResult => result.status === "rejected")
          .map((result) => result.reason);
        if (errors.some((error) => isAuthError(error, 401))) {
          setState({ status: "signed-out" });
        } else if (errors.length === 2 && errors.every((error) => isAuthError(error, 403))) {
          setState({ status: "denied" });
        } else {
          setState({ status: "error", message: errorMessage(errors[0]) });
        }
        return;
      }

      const [serviceResult, incidentResult] = await Promise.allSettled([
        serviceAccess ? listServices(organisationId, { status: "active", limit: 100 }, signal) : Promise.resolve(null),
        incidentAccess ? listIncidents(organisationId, { limit: 50, offset: 0 }, signal) : Promise.resolve(null),
      ]);
      if (signal?.aborted) return;

      const services = serviceResult.status === "fulfilled" ? serviceResult.value?.items ?? [] : [];
      const incidents = incidentResult.status === "fulfilled" ? incidentResult.value?.items ?? [] : [];
      const incidentSummary = incidentResult.status === "fulfilled" ? incidentResult.value : null;

      setState({
        status: "ready",
        organisationName: serviceAccess?.name ?? incidentAccess?.name ?? "Operations workspace",
        role: serviceAccess?.role ?? incidentAccess?.role ?? "member",
        services,
        incidents,
        activeTotal: incidentSummary?.active_total ?? 0,
        highTotal: incidentSummary?.high_total ?? 0,
        unassignedTotal: incidentSummary?.unassigned_total ?? 0,
        serviceError: serviceResult.status === "rejected" ? errorMessage(serviceResult.reason) : null,
        incidentError: incidentResult.status === "rejected" ? errorMessage(incidentResult.reason) : null,
        updatedAt: new Date(),
      });
    } catch (error) {
      if (signal?.aborted) return;
      if (isAuthError(error, 401)) setState({ status: "signed-out" });
      else setState({ status: "error", message: errorMessage(error) });
    }
  }, [organisationId]);

  useEffect(() => {
    let controller = new AbortController();
    void load(controller.signal);
    const refresh = () => {
      if (document.visibilityState !== "visible") return;
      controller.abort();
      controller = new AbortController();
      void load(controller.signal);
    };
    const interval = window.setInterval(refresh, 15_000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", refresh);
      controller.abort();
    };
  }, [load]);

  const serviceCounts = useMemo(() => {
    if (state.status !== "ready") return { healthy: 0, attention: 0, unknown: 0 };
    return state.services.reduce(
      (counts, service) => {
        if (service.health_status === "healthy") counts.healthy += 1;
        else if (service.health_status === "unknown") counts.unknown += 1;
        else counts.attention += 1;
        return counts;
      },
      { healthy: 0, attention: 0, unknown: 0 },
    );
  }, [state]);

  if (state.status === "loading") {
    return <main className="inventory-page"><p className="inventory-loading" role="status">Loading operations overview…</p></main>;
  }
  if (state.status === "signed-out") {
    return <main className="inventory-page"><section className="inventory-gate"><h1>Sign in to continue</h1><p>Your session is not active.</p><a className="primary-button" href="/api/v1/auth/oidc/start">Continue to sign in</a></section></main>;
  }
  if (state.status === "denied") {
    return <main className="inventory-page"><section className="inventory-gate"><h1>Operations overview unavailable</h1><p>You do not have access to services or incident operations for this organisation.</p><Link className="primary-button" href="/">Back to organisations</Link></section></main>;
  }
  if (state.status === "error") {
    return <main className="inventory-page"><section className="inventory-gate"><h1>Could not load operations</h1><p role="alert">{state.message}</p><button type="button" className="primary-button" onClick={() => void load()}>Try again</button></section></main>;
  }

  const activeIncidents = state.incidents.filter((incident) => ["open", "acknowledged", "investigating"].includes(incident.status));

  return (
    <main className="inventory-page operations-overview">
      <Link className="inventory-back-link" href="/">← All organisations</Link>
      <header className="inventory-header operations-overview-header">
        <div>
          <p className="eyebrow">OPERATIONS CONTROL ROOM</p>
          <h1>{state.organisationName}</h1>
          <p>Current service health, active incidents and operational signals.</p>
        </div>
        <div className="operations-header-meta">
          <span className="inventory-live-indicator"><i /> Live workspace</span>
          <span>Updated {state.updatedAt.toLocaleTimeString()}</span>
          <span>Auto-refresh · every 15 seconds</span>
        </div>
      </header>

      <nav className="operations-quick-nav" aria-label="Operations navigation">
        <Link href={`/organisations/${organisationId}/services`}>Services</Link>
        <Link href={`/organisations/${organisationId}/incidents`}>Incident queue</Link>
        <Link href={`/organisations/${organisationId}/inventory`}>Inventory</Link>
        <Link href={`/organisations/${organisationId}/notifications`}>Notifications</Link>
        <Link href={`/organisations/${organisationId}/reports`}>Reports</Link>
        <Link href={`/organisations/${organisationId}/integrations`}>Integrations</Link>
        <Link href={`/organisations/${organisationId}/email`}>Email</Link>
        <Link href={`/organisations/${organisationId}/members`}>Team</Link>
        <Link href={`/organisations/${organisationId}/audit`}>Audit</Link>
        <Link href={`/organisations/${organisationId}/onboarding`}>Onboarding</Link>
      </nav>

      <section className="operations-kpi-grid" aria-label="Operational summary">
        <article className="operations-kpi-card">
          <span>Active services</span>
          <strong>{state.services.length}</strong>
          <small>Registered and monitored service records</small>
        </article>
        <article className="operations-kpi-card operations-kpi-positive">
          <span>Healthy</span>
          <strong>{serviceCounts.healthy}</strong>
          <small>Latest accepted status is healthy</small>
        </article>
        <article className="operations-kpi-card operations-kpi-warning">
          <span>Needs attention</span>
          <strong>{serviceCounts.attention}</strong>
          <small>Degraded, unavailable or stale</small>
        </article>
        <article className="operations-kpi-card operations-kpi-critical">
          <span>Active incidents</span>
          <strong>{state.activeTotal}</strong>
          <small>{state.highTotal} high/critical · {state.unassignedTotal} unassigned</small>
        </article>
      </section>

      <div className="operations-overview-grid">
        <section className="inventory-panel" aria-labelledby="overview-services-title">
          <div className="inventory-panel-header">
            <div><h2 id="overview-services-title">Service health</h2><p>Latest health state received for each active service.</p></div>
            <Link className="secondary-button" href={`/organisations/${organisationId}/services`}>View all</Link>
          </div>
          {state.serviceError ? <p className="inventory-form-error" role="alert">{state.serviceError}</p> : null}
          {state.services.length === 0 ? <p className="inventory-hint">No active services are available to this account yet.</p> : (
            <ul className="operations-record-list">
              {state.services.slice(0, 8).map((service) => (
                <li key={service.id}>
                  <div><strong>{service.name}</strong><small>{service.identifier} · {service.environment} · {service.criticality}</small><small>Last signal: {formatWhen(service.last_occurred_at)}</small></div>
                  <span className={`inventory-badge ${healthClass(service.health_status)}`}>{healthLabel(service.health_status)}</span>
                </li>
              ))}
            </ul>
          )}
          {serviceCounts.unknown > 0 ? <p className="inventory-hint">{serviceCounts.unknown} service(s) have not received monitoring events. They are intentionally not marked healthy.</p> : null}
        </section>

        <section className="inventory-panel" aria-labelledby="overview-incidents-title">
          <div className="inventory-panel-header">
            <div><h2 id="overview-incidents-title">Active incident queue</h2><p>Open, acknowledged and investigating incidents.</p></div>
            <Link className="secondary-button" href={`/organisations/${organisationId}/incidents`}>Open queue</Link>
          </div>
          {state.incidentError ? <p className="inventory-form-error" role="alert">{state.incidentError}</p> : null}
          {activeIncidents.length === 0 ? <p className="inventory-hint">No active incidents reported.</p> : (
            <ul className="operations-record-list">
              {activeIncidents.slice(0, 8).map((incident) => (
                <li key={incident.id}>
                  <div><strong>{incident.reference} · {incident.title}</strong><small>{incident.service_name ?? incident.service_identifier ?? "Service"} · {incident.assignee_label ?? "Unassigned"}</small><small>Created {formatWhen(incident.created_at)}</small></div>
                  <span className={`inventory-badge ${incident.severity === "critical" || incident.severity === "high" ? "inventory-badge-error" : "inventory-badge-warning"}`}>{incident.severity}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <p className="operations-data-note">Health is based on monitoring events received by OpsPilot. Continuous monitoring requires an active collector or integration sending events; this page does not independently probe infrastructure.</p>
    </main>
  );
}
