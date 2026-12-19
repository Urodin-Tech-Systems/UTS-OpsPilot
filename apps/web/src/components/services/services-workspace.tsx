"use client";

/* eslint-disable @next/next/no-html-link-for-pages -- OIDC start is a server-side redirect route, not a Next.js page */

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  archiveService,
  createIngestionSource,
  createService,
  errorMessage,
  fetchSession,
  fetchServicesAccess,
  getService,
  healthClass,
  healthLabel,
  listAssets,
  listIngestionSources,
  listMembers,
  listMonitoringEvents,
  listServices,
  listSites,
  restoreService,
  revokeIngestionSource,
  rotateIngestionSource,
  updateService,
  type Asset,
  type InventoryAccess,
  type Member,
  type MonitoringEvent,
  type MonitoringSource,
  type Service,
  type ServiceCriticality,
  type ServiceEnvironment,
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

function HealthBadge({ service }: { service: Service }) {
  return (
    <span className={`inventory-badge ${healthClass(service.health_status)}`}>
      {service.status === "archived" ? "Archived" : healthLabel(service.health_status)}
    </span>
  );
}

function formatWhen(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export function ServicesWorkspace({ organisationId }: { organisationId: string }) {
  const [page, setPage] = useState<PageState>({ kind: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);

  const [items, setItems] = useState<Service[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [envFilter, setEnvFilter] = useState("");
  const [listState, setListState] = useState<"loading" | "ready" | "error">("loading");
  const [listError, setListError] = useState("");
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);

  const [sites, setSites] = useState<Site[]>([]);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [members, setMembers] = useState<Member[]>([]);

  const [editing, setEditing] = useState<Service | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    identifier: "",
    name: "",
    category: "",
    description: "",
    environment: "production" as ServiceEnvironment,
    criticality: "medium" as ServiceCriticality,
    owner_member_id: "",
    primary_site_id: "",
    asset_ids: [] as string[],
  });

  const [selected, setSelected] = useState<Service | null>(null);
  const selectedId = selected?.id ?? null;
  const [events, setEvents] = useState<MonitoringEvent[]>([]);
  const [sources, setSources] = useState<MonitoringSource[]>([]);
  const [detailError, setDetailError] = useState("");
  const [newToken, setNewToken] = useState<string | null>(null);
  const [sourceLabel, setSourceLabel] = useState("");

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
          setPage({ kind: "unavailable", message: "Your session is missing a security token. Refresh the page to continue." });
          return;
        }
        try {
          const access = await fetchServicesAccess(organisationId, controller.signal);
          if (controller.signal.aborted) return;
          if (!access.permissions.includes("services.read")) {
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
      const result = await listServices(organisationId, {
        status: statusFilter === "active" || statusFilter === "archived" ? statusFilter : undefined,
        environment:
          envFilter === "production" || envFilter === "staging" || envFilter === "development"
            ? envFilter
            : undefined,
        search: appliedSearch || undefined,
        limit: PAGE_SIZE,
        offset,
      });
      setItems(result.items);
      setTotal(result.total ?? result.items.length);
      setLastUpdated(new Date());
      setListState("ready");
    } catch (error) {
      setListError(errorMessage(error));
      setListState((current) => (current === "ready" ? "ready" : "error"));
    }
  }, [organisationId, statusFilter, envFilter, appliedSearch, offset]);

  useEffect(() => {
    if (page.kind !== "ready") return;
    void loadList();
  }, [page.kind, loadList]);

  useEffect(() => {
    if (page.kind !== "ready") return;
    const controller = new AbortController();
    void (async () => {
      try {
        const [siteResult, assetResult] = await Promise.all([
          listSites(organisationId, { status: "active", limit: 100 }, controller.signal),
          listAssets(organisationId, { limit: 100 }, controller.signal),
        ]);
        if (controller.signal.aborted) return;
        setSites(siteResult.items);
        setAssets(assetResult.items.filter((a) => a.status !== "archived"));
      } catch {
        // Reference data is optional for read workflows; forms still work.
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
          // Owner picker stays empty when member listing is unavailable.
        }
      }
    })();
    return () => controller.abort();
  }, [organisationId, page]);

  const loadDetail = useCallback(
    async (serviceId: string) => {
      setDetailError("");
      try {
        const [detail, eventResult, sourceResult] = await Promise.all([
          getService(organisationId, serviceId),
          listMonitoringEvents(organisationId, serviceId, { limit: 20 }),
          listIngestionSources(organisationId, serviceId),
        ]);
        setSelected(detail);
        setEvents(eventResult.items);
        setSources(sourceResult);
      } catch (error) {
        setDetailError(errorMessage(error));
      }
    },
    [organisationId],
  );

  // Keep operational health current without polling in background tabs.
  useEffect(() => {
    if (page.kind !== "ready") return;
    const refresh = () => {
      if (document.visibilityState !== "visible") return;
      void loadList();
      if (selectedId) void loadDetail(selectedId);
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

  function openCreate() {
    setEditing(null);
    setFormError("");
    setForm({
      identifier: "",
      name: "",
      category: "",
      description: "",
      environment: "production",
      criticality: "medium",
      owner_member_id: "",
      primary_site_id: "",
      asset_ids: [],
    });
    setShowForm(true);
  }

  function openEdit(service: Service) {
    setEditing(service);
    setFormError("");
    setForm({
      identifier: service.identifier,
      name: service.name,
      category: service.category,
      description: service.description ?? "",
      environment: service.environment,
      criticality: service.criticality,
      owner_member_id: service.owner_member_id ?? "",
      primary_site_id: service.primary_site_id ?? "",
      asset_ids: service.asset_ids,
    });
    setShowForm(true);
  }

  async function handleAccessLost(error: unknown) {
    if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
      setReloadToken((v) => v + 1);
      return true;
    }
    return false;
  }

  async function submitForm(event: React.FormEvent) {
    event.preventDefault();
    if (page.kind !== "ready") return;
    setBusy(true);
    setFormError("");
    try {
      if (editing) {
        await updateService(
          organisationId,
          editing.id,
          {
            name: form.name.trim(),
            category: form.category.trim(),
            description: form.description.trim() || null,
            environment: form.environment,
            criticality: form.criticality,
            owner_member_id: form.owner_member_id || null,
            primary_site_id: form.primary_site_id || null,
            asset_ids: form.asset_ids,
          },
          page.csrf,
        );
        setNotice("Service updated.");
      } else {
        await createService(
          organisationId,
          {
            identifier: form.identifier.trim().toLowerCase(),
            name: form.name.trim(),
            category: form.category.trim(),
            description: form.description.trim() || null,
            environment: form.environment,
            criticality: form.criticality,
            owner_member_id: form.owner_member_id || null,
            primary_site_id: form.primary_site_id || null,
            asset_ids: form.asset_ids,
          },
          page.csrf,
        );
        setNotice("Service registered. It shows as “Not monitored” until a monitoring event arrives.");
      }
      setShowForm(false);
      setEditing(null);
      await loadList();
    } catch (error) {
      if (await handleAccessLost(error)) return;
      setFormError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function toggleArchive(service: Service) {
    if (page.kind !== "ready") return;
    setBusy(true);
    try {
      if (service.status === "archived") {
        await restoreService(organisationId, service.id, page.csrf);
        setNotice("Service restored. Create a new ingestion source to resume monitoring.");
      } else {
        await archiveService(organisationId, service.id, page.csrf);
        setNotice("Service archived. Its ingestion sources were revoked.");
      }
      await loadList();
      if (selected?.id === service.id) await loadDetail(service.id);
    } catch (error) {
      if (await handleAccessLost(error)) return;
      setNotice(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateSource(event: React.FormEvent) {
    event.preventDefault();
    if (page.kind !== "ready" || !selected || !sourceLabel.trim()) return;
    setBusy(true);
    try {
      const created = await createIngestionSource(
        organisationId,
        selected.id,
        { label: sourceLabel.trim() },
        page.csrf,
      );
      setNewToken(created.token);
      setSourceLabel("");
      await loadDetail(selected.id);
    } catch (error) {
      if (await handleAccessLost(error)) return;
      setDetailError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function handleRotate(source: MonitoringSource) {
    if (page.kind !== "ready" || !selected) return;
    setBusy(true);
    try {
      const rotated = await rotateIngestionSource(organisationId, selected.id, source.id, page.csrf);
      setNewToken(rotated.token);
      await loadDetail(selected.id);
    } catch (error) {
      if (await handleAccessLost(error)) return;
      setDetailError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function handleRevoke(source: MonitoringSource) {
    if (page.kind !== "ready" || !selected) return;
    setBusy(true);
    try {
      await revokeIngestionSource(organisationId, selected.id, source.id, page.csrf);
      setNotice("Ingestion source revoked.");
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
        <p className="inventory-loading" role="status">Loading services access…</p>
      </main>
    );
  }
  if (page.kind === "signedOut") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Sign in to view services</h1>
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
          <p className="eyebrow">ACCESS DENIED</p>
          <h1>Services are not available</h1>
          <p>You do not have an active membership for this organisation.</p>
          <Link className="primary-button" href="/">Back to organizations</Link>
        </section>
      </main>
    );
  }
  if (page.kind === "notFound") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate">
          <p className="eyebrow">NOT FOUND</p>
          <h1>Organisation not found</h1>
          <p>Check the organisation link and try again.</p>
          <Link className="primary-button" href="/">Back to organizations</Link>
        </section>
      </main>
    );
  }
  if (page.kind === "unavailable") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate">
          <p className="eyebrow">TEMPORARILY UNAVAILABLE</p>
          <h1>We could not load services</h1>
          <p role="alert">{page.message}</p>
          <button type="button" className="primary-button" onClick={() => setReloadToken((v) => v + 1)}>Try again</button>
        </section>
      </main>
    );
  }

  const { access } = page;
  const canWrite = access.permissions.includes("services.write");
  const canManage = access.permissions.includes("services.manage");
  const roleLabel =
    { owner: "Owner", admin: "Admin", member: "Member", viewer: "Viewer" }[access.role] ?? access.role;
  const assetName = (id: string) => assets.find((a) => a.id === id)?.name ?? id;

  return (
    <main className="inventory-page">
      <Link className="inventory-back-link" href={`/organisations/${organisationId}/overview`}>← Operations overview</Link>
      <header className="inventory-header">
        <div>
          <p className="eyebrow">SERVICE REGISTRY</p>
          <h1>{access.name}</h1>
          <p>Role: <strong>{roleLabel}</strong> · Services and monitoring health</p>
        </div>
        <nav className="organisation-nav" aria-label="Organisation sections">
          <Link className="secondary-button" href={`/organisations/${organisationId}/inventory`}>Inventory</Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/members`}>Members</Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/audit`}>Audit trail</Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/onboarding`}>Onboarding</Link>
        </nav>
      </header>

      <div className="inventory-announcement" role="status" aria-live="polite">{notice}</div>
      <section className="inventory-panel" aria-labelledby="services-title">
        <div className="inventory-panel-header">
          <h2 id="services-title">Registered services</h2>
          {canWrite && (
            <button type="button" className="primary-button" onClick={openCreate}>Register service</button>
          )}
        </div>
        <div className="inventory-live-strip" role="status">
          <span className={`inventory-live-indicator${listError ? " is-stale" : ""}`}><i /> {listError ? "Updates delayed" : "Live updates"}</span>
          <span>{listError ? "Last successful update" : "Updated"} {lastUpdated ? lastUpdated.toLocaleTimeString() : "when data loads"} · refreshes every 15 seconds</span>
          {listError ? <span className="inventory-live-error">{listError}</span> : null}
          <button type="button" className="link-button" onClick={() => { void loadList(); if (selected) void loadDetail(selected.id); }}>Refresh now</button>
        </div>
        <div className="inventory-toolbar">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setOffset(0);
              setAppliedSearch(search.trim());
            }}
          >
            <label className="inventory-field-inline">
              Search
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Name, identifier or category"
              />
            </label>
            <button type="submit" className="secondary-button">Search</button>
          </form>
          <label className="inventory-field-inline">
            Environment
            <select value={envFilter} onChange={(e) => { setEnvFilter(e.target.value); setOffset(0); }}>
              <option value="">All</option>
              <option value="production">Production</option>
              <option value="staging">Staging</option>
              <option value="development">Development</option>
            </select>
          </label>
          <label className="inventory-field-inline">
            Status
            <select value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setOffset(0); }}>
              <option value="">All</option>
              <option value="active">Active</option>
              <option value="archived">Archived</option>
            </select>
          </label>
        </div>

        {listState === "loading" && <LoadingState label="Loading services…" />}
        {listState === "error" && <ErrorState message={listError} onRetry={() => void loadList()} />}
        {listState === "ready" && items.length === 0 && (
          <EmptyState
            title="No services registered yet"
            action={
              canWrite ? (
                <button type="button" className="primary-button" onClick={openCreate}>Register your first service</button>
              ) : (
                <p>Ask an administrator to register a service.</p>
              )
            }
          >
            <p>A service appears as “Not monitored” until its first monitoring event arrives.</p>
          </EmptyState>
        )}
        {listState === "ready" && items.length > 0 && (
          <>
            <ul className="inventory-list">
              {items.map((service) => (
                <li key={service.id} className="inventory-record">
                  <div>
                    <p className="inventory-record-title">
                      {service.name} <HealthBadge service={service} />
                    </p>
                    <p className="inventory-record-meta">
                      {service.identifier} · {service.category} · {service.environment} · {service.criticality}
                    </p>
                    <p className="inventory-record-meta">
                      {service.owner_label ? `Owner: ${service.owner_label} · ` : ""}
                      {service.primary_site_name ? `Site: ${service.primary_site_name} · ` : ""}
                      {service.asset_count} asset{service.asset_count === 1 ? "" : "s"} ·{" "}
                      {service.event_count} event{service.event_count === 1 ? "" : "s"}
                      {service.last_occurred_at
                        ? ` · Last event ${formatWhen(service.last_occurred_at)} (${service.last_severity ?? "—"})`
                        : " · No monitoring events yet"}
                    </p>
                    {service.health_status === "stale" && (
                      <p className="inventory-record-meta">Monitoring data is stale (no fresh event within 30 minutes); last severity was {service.last_severity ?? "unknown"}.</p>
                    )}
                    {service.health_status === "unknown" && (
                      <p className="inventory-record-meta">Not yet monitored — absence of failures is not reported as healthy.</p>
                    )}
                  </div>
                  <div className="inventory-record-actions">
                    <button type="button" className="secondary-button" onClick={() => void loadDetail(service.id)}>
                      Details &amp; health
                    </button>
                    {canWrite && service.status !== "archived" && (
                      <button type="button" className="secondary-button" onClick={() => openEdit(service)}>Edit</button>
                    )}
                    {canManage && (
                      <button type="button" className={service.status === "archived" ? "secondary-button" : "secondary-button inventory-danger-button"} disabled={busy} onClick={() => void toggleArchive(service)}>
                        {service.status === "archived" ? "Restore" : "Archive"}
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
            <div className="inventory-pagination">
              <button type="button" className="secondary-button" disabled={offset === 0} onClick={() => setOffset((o) => Math.max(0, o - PAGE_SIZE))}>
                Previous
              </button>
              <span>{total === 0 ? 0 : offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}</span>
              <button type="button" className="secondary-button" disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset((o) => o + PAGE_SIZE)}>
                Next
              </button>
            </div>
          </>
        )}
      </section>

      {showForm && canWrite && (
        <section className="inventory-panel" aria-labelledby="service-form-title">
          <h2 id="service-form-title">{editing ? "Edit service" : "Register service"}</h2>
          {formError && <p className="inventory-form-error" role="alert">{formError}</p>}
          <form className="inventory-form" onSubmit={submitForm}>
            <div className="inventory-form-grid">
              <label className="inventory-field">
                Name
                <input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
              </label>
              {!editing && (
                <label className="inventory-field">
                  Identifier (lowercase, unique in organisation)
                  <input required value={form.identifier} onChange={(e) => setForm({ ...form, identifier: e.target.value })} placeholder="payments-api" />
                </label>
              )}
              <label className="inventory-field">
                Category
                <input required value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} />
              </label>
              <label className="inventory-field">
                Environment
                <select value={form.environment} onChange={(e) => setForm({ ...form, environment: e.target.value as ServiceEnvironment })}>
                  <option value="production">Production</option>
                  <option value="staging">Staging</option>
                  <option value="development">Development</option>
                </select>
              </label>
              <label className="inventory-field">
                Criticality
                <select value={form.criticality} onChange={(e) => setForm({ ...form, criticality: e.target.value as ServiceCriticality })}>
                  <option value="critical">Critical</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                </select>
              </label>
              <label className="inventory-field">
                Operational owner
                <select value={form.owner_member_id} onChange={(e) => setForm({ ...form, owner_member_id: e.target.value })}>
                  <option value="">No owner assigned</option>
                  {members.map((m) => (
                    <option key={m.id} value={m.id}>{m.display_name ?? m.email}</option>
                  ))}
                </select>
              </label>
              <label className="inventory-field">
                Primary site
                <select value={form.primary_site_id} onChange={(e) => setForm({ ...form, primary_site_id: e.target.value })}>
                  <option value="">No primary site</option>
                  {sites.map((s) => (
                    <option key={s.id} value={s.id}>{s.name}</option>
                  ))}
                </select>
              </label>
            </div>
            <label className="inventory-field">
              Description
              <textarea value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} rows={3} />
            </label>
            {assets.length > 0 && (
              <fieldset className="inventory-field">
                <legend>Associated assets</legend>
                {assets.map((asset) => (
                  <label key={asset.id} className="inventory-field-inline">
                    <input
                      type="checkbox"
                      checked={form.asset_ids.includes(asset.id)}
                      onChange={(e) =>
                        setForm({
                          ...form,
                          asset_ids: e.target.checked
                            ? [...form.asset_ids, asset.id]
                            : form.asset_ids.filter((id) => id !== asset.id),
                        })
                      }
                    />
                    {asset.name} ({asset.asset_type})
                  </label>
                ))}
              </fieldset>
            )}
            <div className="inventory-form-actions">
              <button type="submit" className="primary-button" disabled={busy}>
                {busy ? "Saving…" : editing ? "Save changes" : "Register service"}
              </button>
              <button type="button" className="secondary-button" onClick={() => setShowForm(false)}>Cancel</button>
            </div>
          </form>
        </section>
      )}

      {selected && (
        <div className="inventory-detail-backdrop" onClick={() => setSelected(null)}>
          <section
            className="inventory-panel inventory-detail-drawer"
            role="dialog"
            aria-modal="true"
            aria-labelledby="service-detail-title"
            onClick={(event) => event.stopPropagation()}
          >
          <div className="inventory-panel-header">
            <h2 id="service-detail-title">{selected.name} — health &amp; history</h2>
            <button type="button" className="secondary-button" onClick={() => setSelected(null)}>Close</button>
          </div>
          {newToken && (
            <div className="inventory-error" role="alert">
              <p><strong>New ingestion token (shown once):</strong></p>
              <p><code>{newToken}</code></p>
              <p>Copy it now and store it in your monitoring system. It cannot be retrieved again; rotate the source if it is lost.</p>
              <button type="button" className="secondary-button" onClick={() => setNewToken(null)}>I have saved it</button>
            </div>
          )}
          {detailError && <p className="inventory-form-error" role="alert">{detailError}</p>}
          <p className="inventory-record-meta">
            <HealthBadge service={selected} /> {selected.identifier} · {selected.environment} · {selected.criticality}
            {selected.primary_site_name ? ` · Site: ${selected.primary_site_name}` : ""}
            {selected.owner_label ? ` · Owner: ${selected.owner_label}` : ""}
          </p>
          {selected.description && <p>{selected.description}</p>}
          <p className="inventory-record-meta">
            {selected.health_status === "unknown"
              ? "Not yet monitored: no monitoring events have been received for this service."
              : selected.health_status === "stale"
                ? `Stale monitoring data: latest event ${formatWhen(selected.last_occurred_at)} (severity ${selected.last_severity ?? "—"}).`
                : `Latest event: ${selected.last_event_type ?? "—"} / ${selected.last_severity ?? "—"} at ${formatWhen(selected.last_occurred_at)} (received ${formatWhen(selected.last_received_at)}).`}
          </p>
          <h3>Associated assets</h3>
          {selected.asset_ids.length === 0 ? (
            <p>No assets associated.</p>
          ) : (
            <ul>
              {selected.asset_ids.map((id) => (
                <li key={id}>{assetName(id)}</li>
              ))}
            </ul>
          )}
          <h3>Recent monitoring events</h3>
          {events.length === 0 ? (
            <p>No events yet. Configure an ingestion source below and send a test event.</p>
          ) : (
            <ul className="inventory-list">
              {events.map((event) => (
                <li key={event.id} className="inventory-record">
                  <div>
                    <p className="inventory-record-title">
                      {event.event_type} · {event.severity}
                      <span className={`inventory-badge ${healthClass(event.severity === "ok" ? "healthy" : event.severity === "warning" ? "degraded" : "unavailable")}`}>
                        {event.severity === "ok" ? "OK" : event.severity === "warning" ? "Warning" : "Critical"}
                      </span>
                    </p>
                    <p className="inventory-record-meta">
                      Occurred {formatWhen(event.occurred_at)} · Received {formatWhen(event.received_at)} · Source event {event.source_event_id}
                      {event.asset_id ? ` · Asset: ${assetName(event.asset_id)}` : ""}
                    </p>
                    {event.message && <p>{event.message}</p>}
                  </div>
                </li>
              ))}
            </ul>
          )}
          <h3>Ingestion sources</h3>
          <p className="inventory-hint">
            Send events to <code>POST /api/v1/services/{selected.id}/monitoring-events</code> with header{" "}
            <code>X-OpsPilot-Ingestion-Token</code> and a JSON body containing source_event_id, event_type,
            severity and occurred_at. Tokens are shown once and stored only as hashes.
          </p>
          {sources.length === 0 ? (
            <p>No ingestion sources yet.</p>
          ) : (
            <ul className="inventory-list">
              {sources.map((source) => (
                <li key={source.id} className="inventory-record">
                  <div>
                    <p className="inventory-record-title">
                      {source.label} <span className={`inventory-badge ${source.status === "active" ? "inventory-badge-active" : "inventory-badge-archived"}`}>{source.status}</span>
                    </p>
                    <p className="inventory-record-meta">
                      Created {formatWhen(source.created_at)} · Last used {formatWhen(source.last_used_at)}
                    </p>
                  </div>
                  {canWrite && source.status === "active" && (
                    <div className="inventory-record-actions">
                      <button type="button" className="secondary-button" disabled={busy} onClick={() => void handleRotate(source)}>Rotate token</button>
                      {canManage && (
                        <button type="button" className="secondary-button inventory-danger-button" disabled={busy} onClick={() => void handleRevoke(source)}>Revoke</button>
                      )}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
          {canWrite && selected.status !== "archived" && (
            <form onSubmit={handleCreateSource} className="inventory-form">
              <label className="inventory-field">
                New source label
                <input value={sourceLabel} onChange={(e) => setSourceLabel(e.target.value)} placeholder="e.g. prometheus-prod" required />
              </label>
              <div className="inventory-form-actions">
                <button type="submit" className="primary-button" disabled={busy || !sourceLabel.trim()}>
                  Create ingestion source
                </button>
              </div>
            </form>
          )}
          </section>
        </div>
      )}
    </main>
  );
}
