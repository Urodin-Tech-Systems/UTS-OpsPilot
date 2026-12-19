"use client";

/* eslint-disable @next/next/no-html-link-for-pages -- OIDC start is a server-side redirect route, not a Next.js page */

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  acknowledgeIncident,
  addIncidentNote,
  assignIncident,
  closeIncident,
  createIncident,
  errorMessage,
  fetchIncidentsAccess,
  fetchSession,
  getIncident,
  incidentActivityLabel,
  incidentSeverityClass,
  incidentSeverityLabel,
  incidentStatusClass,
  incidentStatusLabel,
  listAssets,
  listIncidents,
  listMembers,
  listServices,
  listSites,
  reopenIncident,
  resolveIncident,
  setIncidentSeverity,
  startIncidentInvestigation,
  type Asset,
  type Incident,
  type IncidentDetail,
  type IncidentSeverity,
  type IncidentStatus,
  type InventoryAccess,
  type Member,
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
const PAGE_SIZE = 20;
const SEVERITIES: IncidentSeverity[] = ["critical", "high", "medium", "low"];
const STATUSES: IncidentStatus[] = ["open", "acknowledged", "investigating", "resolved", "closed"];

function StatusBadge({ incident }: { incident: Incident }) {
  return (
    <span className={`inventory-badge ${incidentStatusClass(incident.status)}`}>
      {incidentStatusLabel(incident.status)}
    </span>
  );
}

function SeverityBadge({ incident }: { incident: Incident }) {
  return (
    <span className={`inventory-badge ${incidentSeverityClass(incident.severity)}`}>
      {incidentSeverityLabel(incident.severity)}
    </span>
  );
}

function formatWhen(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export function IncidentsWorkspace({ organisationId }: { organisationId: string }) {
  const [page, setPage] = useState<PageState>({ kind: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);

  const [items, setItems] = useState<Incident[]>([]);
  const [total, setTotal] = useState(0);
  const [activeTotal, setActiveTotal] = useState(0);
  const [highTotal, setHighTotal] = useState(0);
  const [unassignedTotal, setUnassignedTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [assigneeFilter, setAssigneeFilter] = useState("");
  const [listState, setListState] = useState<"loading" | "ready" | "error">("loading");
  const [listError, setListError] = useState("");
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);

  const [services, setServices] = useState<Service[]>([]);
  const [sites, setSites] = useState<Site[]>([]);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [members, setMembers] = useState<Member[]>([]);

  const [showForm, setShowForm] = useState(false);
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    title: "",
    description: "",
    severity: "high" as IncidentSeverity,
    service_id: "",
    site_id: "",
    asset_id: "",
    assignee_member_id: "",
  });

  const [selected, setSelected] = useState<IncidentDetail | null>(null);
  const selectedId = selected?.id ?? null;
  const [detailError, setDetailError] = useState("");
  const [noteText, setNoteText] = useState("");
  const [resolutionText, setResolutionText] = useState("");
  const [reopenText, setReopenText] = useState("");
  const [assignValue, setAssignValue] = useState("");
  const [severityValue, setSeverityValue] = useState<IncidentSeverity>("high");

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
        if (!session.csrf_token) {
          setPage({
            kind: "unavailable",
            message: "Your session is missing a security token. Refresh the page to continue.",
          });
          return;
        }
        try {
          const access = await fetchIncidentsAccess(organisationId, controller.signal);
          if (controller.signal.aborted) return;
          if (!access.permissions.includes("incidents.read")) {
            setPage({ kind: "denied" });
            return;
          }
          setPage({ kind: "ready", access, csrf: session.csrf_token });
        } catch (error) {
          if (controller.signal.aborted) return;
          if (error instanceof ApiError && error.status === 401) {
            setPage({ kind: "signedOut" });
            return;
          }
          if (error instanceof ApiError && error.status === 403) {
            setPage({ kind: "denied" });
            return;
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

  const loadList = useCallback(async () => {
    setListError("");
    setListState((current) => (current === "ready" ? "ready" : "loading"));
    try {
      const result = await listIncidents(organisationId, {
        status: STATUSES.includes(statusFilter as IncidentStatus)
          ? (statusFilter as IncidentStatus)
          : undefined,
        severity: SEVERITIES.includes(severityFilter as IncidentSeverity)
          ? (severityFilter as IncidentSeverity)
          : undefined,
        unassigned: assigneeFilter === "unassigned",
        assigneeMemberId:
          assigneeFilter && assigneeFilter !== "unassigned" ? assigneeFilter : undefined,
        search: appliedSearch || undefined,
        limit: PAGE_SIZE,
        offset,
      });
      setItems(result.items);
      setTotal(result.total ?? result.items.length);
      setActiveTotal(result.active_total ?? 0);
      setHighTotal(result.high_total ?? 0);
      setUnassignedTotal(result.unassigned_total ?? 0);
      setLastUpdated(new Date());
      setListState("ready");
    } catch (error) {
      setListError(errorMessage(error));
      setListState((current) => (current === "ready" ? "ready" : "error"));
    }
  }, [organisationId, statusFilter, severityFilter, assigneeFilter, appliedSearch, offset]);

  useEffect(() => {
    if (page.kind !== "ready") return;
    void loadList();
  }, [page.kind, loadList]);

  useEffect(() => {
    if (page.kind !== "ready") return;
    const controller = new AbortController();
    void (async () => {
      try {
        const [serviceResult, siteResult, assetResult] = await Promise.all([
          listServices(organisationId, { status: "active", limit: 100 }, controller.signal),
          listSites(organisationId, { status: "active", limit: 100 }, controller.signal),
          listAssets(organisationId, { limit: 100 }, controller.signal),
        ]);
        if (controller.signal.aborted) return;
        setServices(serviceResult.items);
        setSites(siteResult.items);
        setAssets(assetResult.items.filter((a) => a.status !== "archived"));
      } catch {
        // Reference data is optional for read workflows.
      }
      if (page.access.permissions.includes("members.read")) {
        try {
          const memberResult = await listMembers(
            organisationId,
            { status: "active", limit: 100 },
            controller.signal,
          );
          if (!controller.signal.aborted) setMembers(memberResult.items);
        } catch {
          // Assignee pickers stay empty when member listing is unavailable.
        }
      }
    })();
    return () => controller.abort();
  }, [organisationId, page]);

  const loadDetail = useCallback(
    async (incidentId: string, preserveDrafts = false) => {
      setDetailError("");
      try {
        const detail = await getIncident(organisationId, incidentId);
        setSelected(detail);
        if (!preserveDrafts) {
          setAssignValue(detail.assignee_member_id ?? "");
          setSeverityValue(detail.severity);
        }
        // Drafts (resolution/reopen text) are intentionally NOT reset here:
        // a background reload landing after the user starts typing must not
        // wipe their draft. Drafts are cleared on successful submit.
      } catch (error) {
        setDetailError(errorMessage(error));
      }
    },
    [organisationId],
  );

  // Incident queues refresh automatically while visible; operators can keep
  // the queue open without manually reloading after monitoring events arrive.
  useEffect(() => {
    if (page.kind !== "ready") return;
    const refresh = () => {
      if (document.visibilityState !== "visible") return;
      void loadList();
      if (selectedId) void loadDetail(selectedId, true);
    };
    const interval = window.setInterval(refresh, 15_000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [page.kind, loadList, loadDetail, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setSelected(null);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [selectedId]);

  async function handleAccessLost(error: unknown) {
    if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
      setReloadToken((v) => v + 1);
      return true;
    }
    return false;
  }

  async function runAction(action: () => Promise<unknown>, success: string) {
    if (page.kind !== "ready") return;
    setBusy(true);
    setDetailError("");
    try {
      await action();
      setNotice(success);
      await loadList();
      if (selected) await loadDetail(selected.id);
    } catch (error) {
      if (await handleAccessLost(error)) return;
      setDetailError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function submitForm(event: React.FormEvent) {
    event.preventDefault();
    if (page.kind !== "ready") return;
    setBusy(true);
    setFormError("");
    try {
      const created = await createIncident(
        organisationId,
        {
          title: form.title.trim(),
          description: form.description.trim() || null,
          severity: form.severity,
          service_id: form.service_id,
          site_id: form.site_id || null,
          asset_id: form.asset_id || null,
          assignee_member_id: form.assignee_member_id || null,
        },
        page.csrf,
      );
      setNotice(`Incident ${created.reference} created.`);
      setShowForm(false);
      await loadList();
      await loadDetail(created.id);
    } catch (error) {
      if (await handleAccessLost(error)) return;
      setFormError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function submitNote(event: React.FormEvent) {
    event.preventDefault();
    if (page.kind !== "ready" || !selected || !noteText.trim()) return;
    setBusy(true);
    setDetailError("");
    try {
      await addIncidentNote(organisationId, selected.id, noteText.trim(), page.csrf);
      setNoteText("");
      setNotice("Investigation note added.");
      await loadDetail(selected.id);
    } catch (error) {
      if (await handleAccessLost(error)) return;
      setDetailError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function submitResolve(event: React.FormEvent) {
    event.preventDefault();
    if (page.kind !== "ready" || !selected || !resolutionText.trim()) return;
    setBusy(true);
    setDetailError("");
    try {
      await resolveIncident(organisationId, selected.id, resolutionText.trim(), page.csrf);
      setResolutionText("");
      setNotice("Incident resolved.");
      await loadList();
      await loadDetail(selected.id);
    } catch (error) {
      if (await handleAccessLost(error)) return;
      setDetailError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  if (page.kind === "loading") {
    return (
      <main className="inventory-page">
        <p className="inventory-loading" role="status">Loading incidents access…</p>
      </main>
    );
  }
  if (page.kind === "signedOut") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Sign in to view incidents</h1>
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
        <section className="inventory-gate">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Access denied</h1>
          <p>You do not have permission to view incidents for this organisation.</p>
          <Link className="inventory-text-link" href="/">Back to organizations</Link>
        </section>
      </main>
    );
  }
  if (page.kind === "notFound") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Organisation not found</h1>
          <p>The organisation in this address is not valid.</p>
          <Link className="inventory-text-link" href="/">Back to organizations</Link>
        </section>
      </main>
    );
  }
  if (page.kind === "unavailable") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Incidents unavailable</h1>
          <p>{page.message}</p>
          <button type="button" className="secondary-button" onClick={() => setReloadToken((v) => v + 1)}>
            Try again
          </button>
        </section>
      </main>
    );
  }

  const canWrite = page.access.permissions.includes("incidents.write");
  const canManage = page.access.permissions.includes("incidents.manage");
  const isActive = selected
    ? ["open", "acknowledged", "investigating"].includes(selected.status)
    : false;

  return (
    <main className="inventory-page">
      <Link className="inventory-back-link" href={`/organisations/${organisationId}/overview`}>← Operations overview</Link>
      <header className="inventory-header">
        <div>
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Incidents</h1>
          <p className="inventory-subtitle">
            Operational problems for {page.access.name}, from monitoring events or manual reports.
          </p>
        </div>
        <nav className="organisation-nav" aria-label="Organisation sections">
          <Link className="secondary-button" href={`/organisations/${organisationId}/services`}>Services</Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/onboarding`}>Onboarding</Link>
        </nav>
        {canWrite ? (
          <button type="button" className="primary-button" onClick={() => { setFormError(""); setShowForm((v) => !v); }}>
            New incident
          </button>
        ) : null}
      </header>

      <div className="inventory-announcement" role="status" aria-live="polite">{notice}</div>
      {listState === "error" ? (
        <div className="inventory-error" role="alert">
          <span>{listError}</span>
          <button type="button" className="secondary-button" onClick={() => void loadList()}>Retry</button>
        </div>
      ) : null}

      <section className="inventory-panel" aria-labelledby="incidents-title">
        <div className="inventory-panel-header">
          <div>
            <h2 id="incidents-title">Incident queue</h2>
            <p className="inventory-record-meta">
              {activeTotal} active · {highTotal} high or critical · {unassignedTotal} unassigned
            </p>
          </div>
        </div>
        <div className="inventory-live-strip" role="status">
          <span className={`inventory-live-indicator${listError ? " is-stale" : ""}`}><i /> {listError ? "Updates delayed" : "Live updates"}</span>
          <span>{listError ? "Last successful update" : "Updated"} {lastUpdated ? lastUpdated.toLocaleTimeString() : "when data loads"} · refreshes every 15 seconds</span>
          {listError ? <span className="inventory-live-error">{listError}</span> : null}
          <button type="button" className="link-button" onClick={() => { void loadList(); if (selected) void loadDetail(selected.id); }}>Refresh now</button>
        </div>
        <div className="inventory-toolbar">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              setOffset(0);
              setAppliedSearch(search.trim());
            }}
          >
            <label className="inventory-field-inline">
              Search incidents
              <input
                type="search"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Title or INC reference"
              />
            </label>
            <label className="inventory-field-inline">
              Status
              <select value={statusFilter} onChange={(event) => { setStatusFilter(event.target.value); setOffset(0); }}>
                <option value="">All statuses</option>
                {STATUSES.map((status) => (
                  <option key={status} value={status}>{incidentStatusLabel(status)}</option>
                ))}
              </select>
            </label>
            <label className="inventory-field-inline">
              Severity
              <select value={severityFilter} onChange={(event) => { setSeverityFilter(event.target.value); setOffset(0); }}>
                <option value="">All severities</option>
                {SEVERITIES.map((severity) => (
                  <option key={severity} value={severity}>{incidentSeverityLabel(severity)}</option>
                ))}
              </select>
            </label>
            <label className="inventory-field-inline">
              Assignee
              <select value={assigneeFilter} onChange={(event) => { setAssigneeFilter(event.target.value); setOffset(0); }}>
                <option value="">Anyone</option>
                <option value="unassigned">Unassigned only</option>
                {members.map((member) => (
                  <option key={member.id} value={member.id}>{member.display_name ?? member.email}</option>
                ))}
              </select>
            </label>
            <button type="submit" className="secondary-button">Search</button>
          </form>
        </div>

        {listState === "loading" ? (
          <LoadingState label="Loading incidents…" />
        ) : listState === "error" ? (
          <ErrorState message={listError} onRetry={() => void loadList()} />
        ) : items.length === 0 ? (
          <EmptyState title="No incidents found">
            No incidents match the current filters. Monitoring alerts will appear here automatically.
          </EmptyState>
        ) : (
          <ul className="inventory-list">
            {items.map((incident) => (
              <li key={incident.id} className="inventory-record">
                <div>
                  <p className="inventory-record-title">
                    {incident.reference} · {incident.title}
                  </p>
                  <p className="inventory-record-meta">
                    <StatusBadge incident={incident} /> <SeverityBadge incident={incident} />{" "}
                    {incident.service_name ?? incident.service_identifier ?? "Service"}
                  </p>
                  <p className="inventory-record-meta">
                    {incident.source === "monitoring" ? "From monitoring" : "Manual"} ·{" "}
                    {incident.assignee_label ? `Assigned to ${incident.assignee_label}` : "Unassigned"} ·{" "}
                    {incident.event_count} linked event{incident.event_count === 1 ? "" : "s"} ·{" "}
                    {formatWhen(incident.created_at)}
                  </p>
                </div>
                <div className="inventory-record-actions">
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() => void loadDetail(incident.id)}
                  >
                    View incident
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
        <div className="inventory-pagination">
          <button
            type="button"
            className="secondary-button"
            disabled={offset === 0}
            onClick={() => setOffset((value) => Math.max(0, value - PAGE_SIZE))}
          >
            Previous
          </button>
          <span>{total === 0 ? 0 : offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}</span>
          <button
            type="button"
            className="secondary-button"
            disabled={offset + PAGE_SIZE >= total}
            onClick={() => setOffset((value) => value + PAGE_SIZE)}
          >
            Next
          </button>
        </div>
      </section>

      {selected ? (
        <div className="inventory-detail-backdrop" onClick={() => setSelected(null)}>
          <section
            className="inventory-panel inventory-detail-drawer"
            role="dialog"
            aria-modal="true"
            aria-labelledby="incident-detail-title"
            onClick={(event) => event.stopPropagation()}
          >
          <div className="inventory-panel-header">
            <div>
              <h2 id="incident-detail-title">
                {selected.reference} · {selected.title}
              </h2>
              <p className="inventory-record-meta">
                <StatusBadge incident={selected} /> <SeverityBadge incident={selected} />
              </p>
            </div>
            <button type="button" className="secondary-button" onClick={() => setSelected(null)}>
              Close
            </button>
          </div>
          {detailError ? <p className="inventory-form-error" role="alert">{detailError}</p> : null}
          <p className="inventory-record-meta">
            Service:{" "}
            <Link className="inventory-text-link" href={`/organisations/${organisationId}/services`}>
              {selected.service_name ?? selected.service_identifier ?? "Service"}
            </Link>
            {selected.site_name ? ` · Site: ${selected.site_name}` : ""}
            {selected.asset_name ? ` · Asset: ${selected.asset_name}` : ""}
          </p>
          <p className="inventory-record-meta">
            Source: {selected.source === "monitoring" ? "Monitoring event" : "Manual"} · Created{" "}
            {formatWhen(selected.created_at)}
            {selected.creator_label ? ` by ${selected.creator_label}` : " by the monitoring system"}
            {selected.acknowledged_at ? ` · Acknowledged ${formatWhen(selected.acknowledged_at)}` : ""}
          </p>
          {selected.description ? <p>{selected.description}</p> : null}
          {selected.resolution_summary ? (
            <p className="inventory-record-meta">Resolution: {selected.resolution_summary}
              {selected.resolved_at ? ` (${formatWhen(selected.resolved_at)})` : ""}</p>
          ) : null}

          {canWrite && selected.status !== "closed" ? (
            <div className="inventory-record-actions">
              {selected.status === "open" ? (
                <button type="button" className="secondary-button" disabled={busy}
                  onClick={() => void runAction(() => acknowledgeIncident(organisationId, selected.id, page.csrf), "Incident acknowledged.")}>
                  Acknowledge
                </button>
              ) : null}
              {selected.status === "open" || selected.status === "acknowledged" ? (
                <button type="button" className="secondary-button" disabled={busy}
                  onClick={() => void runAction(() => startIncidentInvestigation(organisationId, selected.id, page.csrf), "Investigation started.")}>
                  Start investigation
                </button>
              ) : null}
              {selected.status === "resolved" ? (
                <>
                  <label className="inventory-field-inline">
                    Reopen reason
                    <input value={reopenText} onChange={(event) => setReopenText(event.target.value)} />
                  </label>
                  <button type="button" className="secondary-button" disabled={busy}
                    onClick={() => void runAction(() => reopenIncident(organisationId, selected.id, reopenText.trim() || null, page.csrf), "Incident reopened.")}>
                    Reopen incident
                  </button>
                </>
              ) : null}
              {canManage && selected.status === "resolved" ? (
                <button type="button" className="secondary-button" disabled={busy}
                  onClick={() => void runAction(() => closeIncident(organisationId, selected.id, page.csrf), "Incident closed.")}>
                  Close incident
                </button>
              ) : null}
            </div>
          ) : null}

          {canWrite && selected.status !== "closed" ? (
            <div className="inventory-form-grid">
              <label className="inventory-field">
                Assign to
                <select value={assignValue} onChange={(event) => setAssignValue(event.target.value)}>
                  <option value="">Unassigned</option>
                  {members.map((member) => (
                    <option key={member.id} value={member.id}>{member.display_name ?? member.email}</option>
                  ))}
                </select>
              </label>
              <button type="button" className="secondary-button" disabled={busy}
                onClick={() => void runAction(() => assignIncident(organisationId, selected.id, assignValue || null, page.csrf), "Assignment updated.")}>
                Save assignment
              </button>
              {canManage ? (
                <>
                  <label className="inventory-field">
                    Severity
                    <select value={severityValue} onChange={(event) => setSeverityValue(event.target.value as IncidentSeverity)}>
                      {SEVERITIES.map((severity) => (
                        <option key={severity} value={severity}>{incidentSeverityLabel(severity)}</option>
                      ))}
                    </select>
                  </label>
                  <button type="button" className="secondary-button" disabled={busy}
                    onClick={() => void runAction(() => setIncidentSeverity(organisationId, selected.id, severityValue, page.csrf), "Severity updated.")}>
                    Save severity
                  </button>
                </>
              ) : null}
            </div>
          ) : null}

          {canWrite && isActive ? (
            <>
              <form className="inventory-form" onSubmit={submitNote}>
                <label className="inventory-field">
                  Investigation note
                  <textarea value={noteText} onChange={(event) => setNoteText(event.target.value)} required />
                </label>
                <button type="submit" className="secondary-button" disabled={busy || !noteText.trim()}>
                  Add note
                </button>
              </form>
              <form
                className="inventory-form"
                onSubmit={submitResolve}
              >
                <label className="inventory-field">
                  Resolution summary
                  <textarea value={resolutionText} onChange={(event) => setResolutionText(event.target.value)} required />
                </label>
                <button type="submit" className="secondary-button" disabled={busy || !resolutionText.trim()}>
                  Resolve incident
                </button>
              </form>
            </>
          ) : null}

          <h3>Activity timeline</h3>
          {selected.activity.length === 0 ? (
            <p className="inventory-record-meta">No activity recorded yet.</p>
          ) : (
            <ul className="inventory-list">
              {selected.activity.map((item) => (
                <li key={item.id} className="inventory-record">
                  <div>
                    <p className="inventory-record-title">{incidentActivityLabel(item.action)}</p>
                    <p className="inventory-record-meta">
                      {formatWhen(item.created_at)}
                      {item.actor_label ? ` · ${item.actor_label}` : " · Monitoring system"}
                      {item.from_status || item.to_status
                        ? ` · ${item.from_status ?? "—"} → ${item.to_status ?? "—"}`
                        : ""}
                    </p>
                    {item.note ? <p>{item.note}</p> : null}
                  </div>
                </li>
              ))}
            </ul>
          )}

          <h3>Linked monitoring events</h3>
          {selected.events.length === 0 ? (
            <p className="inventory-record-meta">No monitoring events linked to this incident.</p>
          ) : (
            <ul className="inventory-list">
              {selected.events.map((event) => (
                <li key={event.event_id} className="inventory-record">
                  <div>
                    <p className="inventory-record-title">
                      {event.severity} · {event.event_type} · {event.source_event_id}
                    </p>
                    <p className="inventory-record-meta">
                      Occurred {formatWhen(event.occurred_at)} · Received {formatWhen(event.received_at)}
                    </p>
                    {event.message ? <p>{event.message}</p> : null}
                  </div>
                </li>
              ))}
            </ul>
          )}
          </section>
        </div>
      ) : null}

      {canWrite && showForm ? (
        <section className="inventory-panel" aria-labelledby="incident-form-title">
          <h2 id="incident-form-title">Report an incident</h2>
          {formError ? <p className="inventory-form-error" role="alert">{formError}</p> : null}
          <form className="inventory-form" onSubmit={submitForm}>
            <div className="inventory-form-grid">
              <label className="inventory-field">
                Title
                <input value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} required />
              </label>
              <label className="inventory-field">
                Severity
                <select value={form.severity} onChange={(event) => setForm({ ...form, severity: event.target.value as IncidentSeverity })}>
                  {SEVERITIES.map((severity) => (
                    <option key={severity} value={severity}>{incidentSeverityLabel(severity)}</option>
                  ))}
                </select>
              </label>
              <label className="inventory-field">
                Affected service
                <select value={form.service_id} onChange={(event) => setForm({ ...form, service_id: event.target.value })} required>
                  <option value="">Select a service</option>
                  {services.map((service) => (
                    <option key={service.id} value={service.id}>{service.name} ({service.identifier})</option>
                  ))}
                </select>
              </label>
              <label className="inventory-field">
                Site (optional, defaults to the service site)
                <select value={form.site_id} onChange={(event) => setForm({ ...form, site_id: event.target.value })}>
                  <option value="">Service default</option>
                  {sites.map((site) => (
                    <option key={site.id} value={site.id}>{site.name}</option>
                  ))}
                </select>
              </label>
              <label className="inventory-field">
                Affected asset (optional)
                <select value={form.asset_id} onChange={(event) => setForm({ ...form, asset_id: event.target.value })}>
                  <option value="">None</option>
                  {assets.map((asset) => (
                    <option key={asset.id} value={asset.id}>{asset.name}</option>
                  ))}
                </select>
              </label>
              <label className="inventory-field">
                Assignee (optional)
                <select value={form.assignee_member_id} onChange={(event) => setForm({ ...form, assignee_member_id: event.target.value })}>
                  <option value="">Unassigned</option>
                  {members.map((member) => (
                    <option key={member.id} value={member.id}>{member.display_name ?? member.email}</option>
                  ))}
                </select>
              </label>
              <label className="inventory-field">
                Description
                <textarea value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} />
              </label>
            </div>
            <button type="submit" className="primary-button" disabled={busy || !form.service_id}>
              Create incident
            </button>
          </form>
        </section>
      ) : null}
    </main>
  );
}
