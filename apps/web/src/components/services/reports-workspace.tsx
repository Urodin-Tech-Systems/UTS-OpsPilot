"use client";

/* eslint-disable @next/next/no-html-link-for-pages -- OIDC start is a server-side redirect route, not a Next.js page */

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  downloadIncidentsReportCsv,
  errorMessage,
  fetchReportsAccess,
  fetchSession,
  fetchReportSummary,
  incidentSeverityLabel,
  incidentStatusLabel,
  listServices,
  listSites,
  type IncidentSeverity,
  type IncidentStatus,
  type InventoryAccess,
  type ReportSummary,
  type Service,
  type Site,
} from "@/lib/inventory";
import { EmptyState, ErrorState, LoadingState } from "@/components/inventory/inventory-ui";

type PageState =
  | { kind: "loading" }
  | { kind: "signedOut" }
  | { kind: "denied" }
  | { kind: "notFound" }
  | { kind: "unavailable"; message: string }
  | { kind: "ready"; access: InventoryAccess; csrf: string };

const ORGANISATION_ID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const SEVERITIES: IncidentSeverity[] = ["critical", "high", "medium", "low"];
const STATUSES: IncidentStatus[] = ["open", "acknowledged", "investigating", "resolved", "closed"];

function isoStart(dateValue: string): string | undefined {
  if (!dateValue) return undefined;
  return new Date(`${dateValue}T00:00:00`).toISOString();
}
function isoEnd(dateValue: string): string | undefined {
  if (!dateValue) return undefined;
  return new Date(`${dateValue}T00:00:00`).toISOString();
}

export function ReportsWorkspace({ organisationId }: { organisationId: string }) {
  const [page, setPage] = useState<PageState>({ kind: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [summary, setSummary] = useState<ReportSummary | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [serviceId, setServiceId] = useState("");
  const [siteId, setSiteId] = useState("");
  const [severity, setSeverity] = useState("");
  const [status, setStatus] = useState("");
  const [services, setServices] = useState<Service[]>([]);
  const [sites, setSites] = useState<Site[]>([]);
  const [exportBusy, setExportBusy] = useState(false);

  useEffect(() => {
    if (!ORGANISATION_ID_PATTERN.test(organisationId)) { setPage({ kind: "notFound" }); return; }
    const controller = new AbortController();
    setPage({ kind: "loading" });
    void (async () => {
      try {
        const session = await fetchSession(controller.signal);
        if (controller.signal.aborted) return;
        if (!session.authenticated) { setPage({ kind: "signedOut" }); return; }
        if (!session.csrf_token) {
          setPage({ kind: "unavailable", message: "Your session is missing a security token. Refresh the page to continue." });
          return;
        }
        try {
          const access = await fetchReportsAccess(organisationId, controller.signal);
          if (controller.signal.aborted) return;
          if (!access.permissions.includes("reports.read")) { setPage({ kind: "denied" }); return; }
          setPage({ kind: "ready", access, csrf: session.csrf_token });
        } catch (err) {
          if (controller.signal.aborted) return;
          if (err instanceof ApiError && err.status === 401) { setPage({ kind: "signedOut" }); return; }
          if (err instanceof ApiError && err.status === 403) { setPage({ kind: "denied" }); return; }
          setPage({ kind: "unavailable", message: errorMessage(err) });
        }
      } catch (err) {
        if (controller.signal.aborted) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        setPage({ kind: "unavailable", message: errorMessage(err) });
      }
    })();
    return () => controller.abort();
  }, [organisationId, reloadToken]);

  const filters = useCallback(() => ({
    from: isoStart(fromDate),
    to: isoEnd(toDate),
    serviceId: serviceId || undefined,
    siteId: siteId || undefined,
    severity: SEVERITIES.includes(severity as IncidentSeverity) ? (severity as IncidentSeverity) : undefined,
    status: STATUSES.includes(status as IncidentStatus) ? (status as IncidentStatus) : undefined,
  }), [fromDate, toDate, serviceId, siteId, severity, status]);

  const load = useCallback(async () => {
    setState("loading");
    try {
      setSummary(await fetchReportSummary(organisationId, filters()));
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [organisationId, filters]);

  useEffect(() => { if (page.kind === "ready") void load(); }, [page.kind, load]);

  useEffect(() => {
    if (page.kind !== "ready") return;
    const controller = new AbortController();
    void (async () => {
      try {
        const [svc, st] = await Promise.all([
          listServices(organisationId, { status: "active", limit: 100 }, controller.signal),
          listSites(organisationId, { status: "active", limit: 100 }, controller.signal),
        ]);
        if (controller.signal.aborted) return;
        setServices(svc.items); setSites(st.items);
      } catch { /* filter options are optional */ }
    })();
    return () => controller.abort();
  }, [organisationId, page.kind]);

  async function handleExport() {
    setExportBusy(true); setNotice(null);
    try {
      const blob = await downloadIncidentsReportCsv(organisationId, filters());
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = "incidents-export.csv";
      document.body.appendChild(a); a.click(); a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setNotice(errorMessage(err));
    } finally { setExportBusy(false); }
  }

  if (page.kind === "loading") return (<main className="inventory-page"><LoadingState label="Loading reports..." /></main>);
  if (page.kind === "signedOut") return (
    <main className="inventory-page"><section className="inventory-gate">
      <p className="eyebrow">UTS OPSPILOT</p><h1>Sign in to view reports</h1>
      <p>Your session is not active. Sign in through your organisation provider.</p>
      <a className="primary-button" href="/api/v1/auth/oidc/start">Continue to sign in</a>
      <Link className="inventory-text-link" href="/">Back to organizations</Link>
    </section></main>);
  if (page.kind === "denied") return (
    <main className="inventory-page"><section className="inventory-gate">
      <p className="eyebrow">UTS OPSPILOT</p><h1>Access denied</h1>
      <p>You do not have permission to view reports for this organisation.</p>
      <Link className="inventory-text-link" href="/">Back to organizations</Link>
    </section></main>);
  if (page.kind === "notFound") return (
    <main className="inventory-page"><section className="inventory-gate">
      <p className="eyebrow">UTS OPSPILOT</p><h1>Organisation not found</h1>
      <p>The organisation in this address is not valid.</p>
      <Link className="inventory-text-link" href="/">Back to organizations</Link>
    </section></main>);
  if (page.kind === "unavailable") return (
    <main className="inventory-page"><section className="inventory-gate">
      <p className="eyebrow">UTS OPSPILOT</p><h1>Reports unavailable</h1><p>{page.message}</p>
      <button type="button" className="secondary-button" onClick={() => setReloadToken((v) => v + 1)}>Try again</button>
    </section></main>);

  const canExport = page.access.permissions.includes("reports.export");
  const health = summary?.health_distribution;
  const maxTrend = summary ? Math.max(1, ...summary.trend.map((t) => Math.max(t.created, t.resolved))) : 1;

  return (
    <main className="inventory-page">
      <Link className="inventory-back-link" href={`/organisations/${organisationId}/overview`}>Operations overview</Link>
      <header className="inventory-header">
        <div>
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Operational reports</h1>
          <p className="inventory-subtitle">
            Current-state figures describe live records today; period figures cover the selected range only.
            {summary ? ` Period: ${new Date(summary.period_from).toLocaleDateString()} to ${new Date(summary.period_to).toLocaleDateString()}.` : ""}
          </p>
        </div>
        <nav className="inventory-header-actions" aria-label="Workspace">
          <Link className="secondary-button" href={`/organisations/${organisationId}/services`}>Services</Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/incidents`}>Incidents</Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/notifications`}>Notifications</Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/integrations`}>Integrations</Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/onboarding`}>Onboarding</Link>
          {canExport ? (
            <button type="button" className="primary-button" onClick={() => void handleExport()} disabled={exportBusy}>Export incidents CSV</button>
          ) : null}
        </nav>
      </header>
      {notice ? <p role="alert">{notice}</p> : null}
      <form onSubmit={(e) => { e.preventDefault(); void load(); }} aria-label="Report filters">
        <label>From <input type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)} /></label>
        <label>To <input type="date" value={toDate} onChange={(e) => setToDate(e.target.value)} /></label>
        <label>Service
          <select value={serviceId} onChange={(e) => setServiceId(e.target.value)}>
            <option value="">All services</option>
            {services.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </label>
        <label>Site
          <select value={siteId} onChange={(e) => setSiteId(e.target.value)}>
            <option value="">All sites</option>
            {sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </label>
        <label>Severity
          <select value={severity} onChange={(e) => setSeverity(e.target.value)}>
            <option value="">All severities</option>
            {SEVERITIES.map((s) => <option key={s} value={s}>{incidentSeverityLabel(s)}</option>)}
          </select>
        </label>
        <label>Status
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            {STATUSES.map((s) => <option key={s} value={s}>{incidentStatusLabel(s)}</option>)}
          </select>
        </label>
        <button type="submit" className="primary-button">Apply filters</button>
      </form>
      {state === "loading" ? <LoadingState label="Loading report..." /> : null}
      {state === "error" ? <ErrorState message={error} onRetry={() => void load()} /> : null}
      {state === "ready" && summary ? (
        <>
          <section aria-label="Current state">
            <h2>Current state</h2>
            <ul>
              <li>Services registered: {summary.services_total}</li>
              <li>Monitored: {summary.services_monitored}</li>
              <li>Not monitored: {summary.services_unmonitored}</li>
              <li>Active incidents: {summary.incidents_active}</li>
              <li>Unassigned active incidents: {summary.incidents_unassigned}</li>
            </ul>
            {health ? (
              <div aria-label="Service health distribution">
                {(["healthy", "degraded", "unavailable", "unknown", "stale"] as const).map((k) => (
                  <p key={k}>{k}: {health[k]}</p>
                ))}
              </div>
            ) : null}
            <h3>Active incidents by severity</h3>
            {summary.incidents_by_severity_active.length === 0 ? <p>No active incidents.</p> : (
              <ul>{summary.incidents_by_severity_active.map((c) => <li key={c.name ?? "-"}>{c.name ? incidentSeverityLabel(c.name as IncidentSeverity) : "-"}: {c.count}</li>)}</ul>
            )}
            <h3>Incidents by status</h3>
            {summary.incidents_by_status.length === 0 ? <p>No incidents recorded.</p> : (
              <ul>{summary.incidents_by_status.map((c) => <li key={c.name ?? "-"}>{c.name ? incidentStatusLabel(c.name as IncidentStatus) : "-"}: {c.count}</li>)}</ul>
            )}
          </section>
          <section aria-label="Selected period">
            <h2>Selected period</h2>
            <ul>
              <li>Created in period: {summary.incidents_created_in_period}</li>
              <li>Resolved in period: {summary.incidents_resolved_in_period}</li>
              <li>Average resolution: {summary.avg_resolution_hours === null ? "No resolved incidents in period" : `${summary.avg_resolution_hours.toFixed(1)} hours`}</li>
            </ul>
            <h3>Incidents by service (period)</h3>
            {summary.incidents_by_service_in_period.length === 0 ? (
              <EmptyState title="No incidents in this period">No incidents were created in the selected period with these filters.</EmptyState>
            ) : (
              <table>
                <thead><tr><th>Service</th><th>Created</th></tr></thead>
                <tbody>
                  {summary.incidents_by_service_in_period.map((r) => (
                    <tr key={r.service_id}><td>{r.service_name ?? r.service_identifier ?? r.service_id}</td><td>{r.count}</td></tr>
                  ))}
                </tbody>
              </table>
            )}
            <h3>Trend by day</h3>
            {summary.trend.length === 0 ? <p>No trend data for this period.</p> : (
              <table>
                <thead><tr><th>Day</th><th>Created</th><th>Resolved</th></tr></thead>
                <tbody>
                  {summary.trend.map((t) => (
                    <tr key={t.day}>
                      <td>{t.day}</td><td>{t.created}</td><td>{t.resolved}</td>
                      <td aria-hidden="true">{"#".repeat(Math.max(0, Math.round((t.created / maxTrend) * 20)))}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </>
      ) : null}
    </main>
  );
}
