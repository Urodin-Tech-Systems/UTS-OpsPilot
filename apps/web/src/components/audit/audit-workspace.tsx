"use client";

/* eslint-disable @next/next/no-html-link-for-pages -- OIDC start is a server-side redirect route, not a Next.js page */

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import {
  ApiError,
  downloadAuditExport,
  errorMessage,
  fetchAuditSummary,
  fetchOrganisation,
  fetchSession,
  listAuditEvents,
  type AuditEvent,
  type AuditSummary,
  type OrganisationDetails,
} from "@/lib/inventory";

type PageState =
  | { kind: "loading" }
  | { kind: "signedOut" }
  | { kind: "denied" }
  | { kind: "notFound" }
  | { kind: "unavailable"; message: string }
  | { kind: "ready"; organisation: OrganisationDetails };

const ORGANISATION_ID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const PAGE_SIZE = 20;

function formatTimestamp(value: string | null): string {
  if (!value) return "Not recorded";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function summariseDetails(details: Record<string, unknown>): string {
  const entries = Object.entries(details);
  if (entries.length === 0) return "No additional details recorded.";
  return entries
    .filter(([, v]) => v !== null && v !== undefined && v !== "")
    .map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join(" · ");
}

export function AuditWorkspace({ organisationId }: { organisationId: string }) {
  const [page, setPage] = useState<PageState>({ kind: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [summary, setSummary] = useState<AuditSummary | null>(null);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [actionFilter, setActionFilter] = useState("");
  const [entityTypeFilter, setEntityTypeFilter] = useState("");
  const [fromFilter, setFromFilter] = useState("");
  const [toFilter, setToFilter] = useState("");
  const [applied, setApplied] = useState({ action: "", entityType: "", from: "", to: "" });
  const [listState, setListState] = useState<"loading" | "ready" | "error">("ready");
  const [listError, setListError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  useEffect(() => {
    if (!ORGANISATION_ID_PATTERN.test(organisationId)) {
      setPage({ kind: "notFound" });
      return;
    }
    const controller = new AbortController();
    setPage({ kind: "loading" });
    void (async () => {
      try {
        const session = await fetchSession(controller.signal);
        if (controller.signal.aborted) return;
        if (!session.authenticated) {
          setPage({ kind: "signedOut" });
          return;
        }
        try {
          const organisation = await fetchOrganisation(organisationId, controller.signal);
          if (controller.signal.aborted) return;
          if (!organisation.permissions.includes("audit.read")) {
            setPage({ kind: "denied" });
            return;
          }
          setPage({ kind: "ready", organisation });
        } catch (error) {
          if (controller.signal.aborted) return;
          if (error instanceof ApiError) {
            if (error.status === 401) return setPage({ kind: "signedOut" });
            if (error.status === 403) return setPage({ kind: "denied" });
            if (error.status === 404) return setPage({ kind: "notFound" });
          }
          setPage({ kind: "unavailable", message: errorMessage(error) });
        }
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof DOMException && error.name === "AbortError") return;
        setPage({ kind: "unavailable", message: errorMessage(error) });
      }
    })();
    return () => controller.abort();
  }, [organisationId, reloadToken]);

  useEffect(() => {
    if (page.kind !== "ready") return;
    const controller = new AbortController();
    setListState("loading");
    setListError(null);
    void (async () => {
      try {
        const [nextSummary, nextPage] = await Promise.all([
          fetchAuditSummary(organisationId, controller.signal),
          listAuditEvents(
            organisationId,
            {
              action: applied.action || undefined,
              entity_type: applied.entityType || undefined,
              occurred_from: applied.from ? new Date(applied.from).toISOString() : undefined,
              occurred_to: applied.to ? new Date(applied.to).toISOString() : undefined,
              limit: PAGE_SIZE,
              offset,
            },
            controller.signal,
          ),
        ]);
        if (controller.signal.aborted) return;
        setSummary(nextSummary);
        setEvents(nextPage.items);
        setTotal(nextPage.total);
        setListState("ready");
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof DOMException && error.name === "AbortError") return;
        if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
          setPage(error.status === 401 ? { kind: "signedOut" } : { kind: "denied" });
          return;
        }
        setListState("error");
        setListError(errorMessage(error));
      }
    })();
    return () => controller.abort();
  }, [page.kind, organisationId, applied, offset]);

  function applyFilters(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setOffset(0);
    setApplied({ action: actionFilter.trim(), entityType: entityTypeFilter, from: fromFilter, to: toFilter });
  }

  async function handleExport() {
    setExporting(true);
    setExportError(null);
    try {
      const blob = await downloadAuditExport(organisationId, {
        action: applied.action || undefined,
        entity_type: applied.entityType || undefined,
        occurred_from: applied.from ? new Date(applied.from).toISOString() : undefined,
        occurred_to: applied.to ? new Date(applied.to).toISOString() : undefined,
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "opspilot-audit-export.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        setPage(error.status === 401 ? { kind: "signedOut" } : { kind: "denied" });
        return;
      }
      setExportError(errorMessage(error));
    } finally {
      setExporting(false);
    }
  }

  if (page.kind === "loading") {
    return (
      <main className="inventory-page">
        <p className="inventory-loading" role="status">Loading audit activity…</p>
      </main>
    );
  }
  if (page.kind === "signedOut") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate" aria-labelledby="audit-signin-title">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1 id="audit-signin-title">Sign in to view the audit trail</h1>
          <p>Your session is not active. Sign in through your organisation provider.</p>
          <a className="primary-button" href="/api/v1/auth/oidc/start">Continue to sign in</a>
          <Link className="inventory-text-link" href="/">Back to organizations</Link>
        </section>
      </main>
    );
  }
  if (page.kind === "denied") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate" aria-labelledby="audit-denied-title">
          <p className="eyebrow">ACCESS DENIED</p>
          <h1 id="audit-denied-title">Audit trail is not available</h1>
          <p>
            The audit trail is restricted to organisation owners and administrators.
            Ask an administrator if you need an audit extract.
          </p>
          <Link className="primary-button" href="/">Back to organizations</Link>
        </section>
      </main>
    );
  }
  if (page.kind === "notFound") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate" aria-labelledby="audit-notfound-title">
          <p className="eyebrow">NOT FOUND</p>
          <h1 id="audit-notfound-title">Organisation not found</h1>
          <p>Check the organisation link and try again.</p>
          <Link className="primary-button" href="/">Back to organizations</Link>
        </section>
      </main>
    );
  }
  if (page.kind === "unavailable") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate" aria-labelledby="audit-error-title">
          <p className="eyebrow">TEMPORARILY UNAVAILABLE</p>
          <h1 id="audit-error-title">We could not load the audit trail</h1>
          <p role="alert">{page.message}</p>
          <button type="button" className="primary-button" onClick={() => setReloadToken((v) => v + 1)}>Try again</button>
          <Link className="inventory-text-link" href="/">Back to organizations</Link>
        </section>
      </main>
    );
  }

  const { organisation } = page;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;

  return (
    <main className="inventory-page">
      <Link className="inventory-back-link" href={`/organisations/${organisationId}/overview`}>← Operations overview</Link>
      <header className="inventory-header">
        <div>
          <p className="eyebrow">AUDIT TRAIL</p>
          <h1>{organisation.name}</h1>
          <p>Recorded organisation activity. Entries are append-only and cannot be edited from this view.</p>
        </div>
        <nav className="organisation-nav" aria-label="Organisation sections">
          <Link className="secondary-button" href={`/organisations/${organisationId}/inventory`}>Inventory</Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/members`}>Members</Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/onboarding`}>Onboarding</Link>
        </nav>
      </header>

      <section className="inventory-panel" aria-labelledby="audit-summary-heading">
        <div className="inventory-panel-header">
          <div>
            <h2 id="audit-summary-heading">Audit activity summary</h2>
            <p>Counts are calculated from recorded events in this organisation.</p>
          </div>
          <button type="button" className="primary-button" onClick={handleExport} disabled={exporting || listState === "loading"}>
            {exporting ? "Preparing CSV…" : "Export CSV"}
          </button>
        </div>
        {exportError ? <div className="inventory-error" role="alert"><p>{exportError}</p></div> : null}
        {summary ? (
          <div className="audit-summary-grid">
            <dl className="inventory-record-meta audit-stat-grid">
              <div><dt>Total events</dt><dd>{summary.total_events}</dd></div>
              <div><dt>Last 24 hours</dt><dd>{summary.events_last_24_hours}</dd></div>
              <div><dt>Last 7 days</dt><dd>{summary.events_last_7_days}</dd></div>
              <div><dt>Last 30 days</dt><dd>{summary.events_last_30_days}</dd></div>
              <div><dt>Distinct actions</dt><dd>{summary.distinct_actions}</dd></div>
              <div><dt>Most recent event</dt><dd>{formatTimestamp(summary.last_event_at)}</dd></div>
            </dl>
            <div className="audit-breakdowns">
              <div>
                <h3>Most common actions</h3>
                {summary.by_action.length === 0 ? <p className="inventory-hint">No events recorded yet.</p> : (
                  <ul className="audit-count-list">{summary.by_action.map((row) => <li key={row.name}><span>{row.name}</span><strong>{row.count}</strong></li>)}</ul>
                )}
              </div>
              <div>
                <h3>By resource type</h3>
                {summary.by_entity_type.length === 0 ? <p className="inventory-hint">No events recorded yet.</p> : (
                  <ul className="audit-count-list">{summary.by_entity_type.map((row) => <li key={row.name}><span>{row.name}</span><strong>{row.count}</strong></li>)}</ul>
                )}
              </div>
              <div>
                <h3>Most active members</h3>
                {summary.by_actor.length === 0 ? <p className="inventory-hint">No events recorded yet.</p> : (
                  <ul className="audit-count-list">{summary.by_actor.map((row) => <li key={row.actor_member_id ?? "unknown"}><span>{row.actor_label ?? "Unknown actor"}</span><strong>{row.count}</strong></li>)}</ul>
                )}
              </div>
            </div>
          </div>
        ) : <p className="inventory-loading" role="status">Loading summary…</p>}
      </section>

      <section className="inventory-panel" aria-labelledby="audit-events-heading">
        <div className="inventory-panel-header">
          <div>
            <h2 id="audit-events-heading">Events</h2>
            <p>{total === 0 ? "No events match the current filters." : `${total} recorded event${total === 1 ? "" : "s"} match.`} Export uses the same filters and is capped at 1,000 rows.</p>
          </div>
        </div>
        <form className="inventory-toolbar" aria-label="Filter audit events" onSubmit={applyFilters}>
          <div className="inventory-field inventory-field-inline">
            <label htmlFor="audit-action-filter">Action</label>
            <input id="audit-action-filter" value={actionFilter} onChange={(e) => setActionFilter(e.target.value)} placeholder="e.g. member.updated" />
          </div>
          <div className="inventory-field inventory-field-inline">
            <label htmlFor="audit-entity-filter">Resource type</label>
            <select id="audit-entity-filter" value={entityTypeFilter} onChange={(e) => setEntityTypeFilter(e.target.value)}>
              <option value="">All resource types</option>
              <option value="organisation">Organisation</option>
              <option value="organisation_member">Member</option>
              <option value="site">Site</option>
              <option value="asset">Asset</option>
              <option value="asset_transfer">Asset transfer</option>
            </select>
          </div>
          <div className="inventory-field inventory-field-inline">
            <label htmlFor="audit-from-filter">From</label>
            <input id="audit-from-filter" type="datetime-local" value={fromFilter} onChange={(e) => setFromFilter(e.target.value)} />
          </div>
          <div className="inventory-field inventory-field-inline">
            <label htmlFor="audit-to-filter">To</label>
            <input id="audit-to-filter" type="datetime-local" value={toFilter} onChange={(e) => setToFilter(e.target.value)} />
          </div>
          <button type="submit" className="secondary-button">Apply filters</button>
          <button type="button" className="secondary-button" onClick={() => { setActionFilter(""); setEntityTypeFilter(""); setFromFilter(""); setToFilter(""); setOffset(0); setApplied({ action: "", entityType: "", from: "", to: "" }); }}>Clear</button>
        </form>

        {listState === "loading" ? (
          <p className="inventory-loading" role="status">Loading audit events…</p>
        ) : listState === "error" ? (
          <div className="inventory-error" role="alert">
            <p>{listError ?? "We could not load audit events."}</p>
            <button type="button" className="secondary-button" onClick={() => setReloadToken((v) => v + 1)}>Try again</button>
          </div>
        ) : events.length === 0 ? (
          <div className="inventory-empty">
            <h3>No audit events found</h3>
            <p>There are no recorded events for these filters in this organisation yet. Actions such as member changes, inventory edits and asset transfers will appear here.</p>
          </div>
        ) : (
          <>
            <ul className="inventory-list" aria-label="Audit events">
              {events.map((event) => (
                <li key={event.id} className="inventory-record">
                  <div className="inventory-record-main">
                    <div className="inventory-record-title">
                      <h3>{event.action}</h3>
                      <span className="inventory-badge inventory-badge-active">{event.entity_type}</span>
                    </div>
                    <dl className="inventory-record-meta">
                      <div><dt>Actor</dt><dd>{event.actor_label ?? "Unknown actor"}</dd></div>
                      <div><dt>Resource</dt><dd>{event.entity_id ?? "Not recorded"}</dd></div>
                      <div><dt>When</dt><dd>{formatTimestamp(event.occurred_at)}</dd></div>
                      <div><dt>Details</dt><dd>{summariseDetails(event.details)}</dd></div>
                      {event.request_id ? <div><dt>Request</dt><dd>{event.request_id}</dd></div> : null}
                    </dl>
                  </div>
                </li>
              ))}
            </ul>
            <div className="inventory-pagination">
              <p>Page {currentPage} of {pageCount}</p>
              <div>
                <button type="button" className="secondary-button" disabled={offset === 0} onClick={() => setOffset((v) => Math.max(0, v - PAGE_SIZE))}>Previous</button>
                <button type="button" className="secondary-button" disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset((v) => v + PAGE_SIZE)}>Next</button>
              </div>
            </div>
          </>
        )}
        <p className="inventory-hint">Audit identifiers are shown so a reviewer can correlate an entry with the underlying record. Access to this page is checked by the server for every request.</p>
      </section>
    </main>
  );
}
