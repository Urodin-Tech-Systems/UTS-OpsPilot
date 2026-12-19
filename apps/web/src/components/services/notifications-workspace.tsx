"use client";

/* eslint-disable @next/next/no-html-link-for-pages -- OIDC start is a server-side redirect route, not a Next.js page */

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  errorMessage,
  fetchNotificationsAccess,
  fetchSession,
  getNotificationPreferences,
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  notificationEventLabel,
  updateNotificationPreferences,
  type InventoryAccess,
  type NotificationCategory,
  type NotificationPreferences,
  type OrgNotification,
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

function formatWhen(value: string | null): string {
  if (!value) return "-";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

const CATEGORIES: { value: NotificationCategory; label: string; key: keyof NotificationPreferences }[] = [
  { value: "incidents", label: "Incident lifecycle", key: "incidents_enabled" },
  { value: "assignments", label: "Assignments to me", key: "assignments_enabled" },
  { value: "health", label: "Service health changes", key: "health_enabled" },
];

export function NotificationsWorkspace({ organisationId }: { organisationId: string }) {
  const [page, setPage] = useState<PageState>({ kind: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [items, setItems] = useState<OrgNotification[]>([]);
  const [total, setTotal] = useState(0);
  const [unreadTotal, setUnreadTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [listState, setListState] = useState<"loading" | "ready" | "error">("loading");
  const [listError, setListError] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [prefs, setPrefs] = useState<NotificationPreferences | null>(null);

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
          const access = await fetchNotificationsAccess(organisationId, controller.signal);
          if (controller.signal.aborted) return;
          if (!access.permissions.includes("notifications.read")) { setPage({ kind: "denied" }); return; }
          setPage({ kind: "ready", access, csrf: session.csrf_token });
        } catch (error) {
          if (controller.signal.aborted) return;
          if (error instanceof ApiError && error.status === 401) { setPage({ kind: "signedOut" }); return; }
          if (error instanceof ApiError && error.status === 403) { setPage({ kind: "denied" }); return; }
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
    setListState("loading");
    try {
      const result = await listNotifications(organisationId, { unreadOnly, limit: PAGE_SIZE, offset });
      setItems(result.items);
      setTotal(result.total);
      setUnreadTotal(result.unread_total);
      setListState("ready");
    } catch (error) {
      setListError(errorMessage(error));
      setListState("error");
    }
  }, [organisationId, unreadOnly, offset]);

  useEffect(() => { if (page.kind === "ready") void loadList(); }, [page.kind, loadList]);

  useEffect(() => {
    if (page.kind !== "ready") return;
    const controller = new AbortController();
    void (async () => {
      try {
        const p = await getNotificationPreferences(organisationId, controller.signal);
        if (!controller.signal.aborted) setPrefs(p);
      } catch { /* preferences stay at defaults until loaded */ }
    })();
    return () => controller.abort();
  }, [organisationId, page.kind]);

  async function handleRead(notificationId: string) {
    if (page.kind !== "ready") return;
    setBusy(true); setNotice(null);
    try {
      await markNotificationRead(organisationId, notificationId, page.csrf);
      await loadList();
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) { setReloadToken((v) => v + 1); return; }
      setNotice(errorMessage(error));
    } finally { setBusy(false); }
  }

  async function handleReadAll() {
    if (page.kind !== "ready") return;
    setBusy(true); setNotice(null);
    try {
      const result = await markAllNotificationsRead(organisationId, page.csrf);
      setNotice(`${result.updated} notification${result.updated === 1 ? "" : "s"} marked as read.`);
      await loadList();
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) { setReloadToken((v) => v + 1); return; }
      setNotice(errorMessage(error));
    } finally { setBusy(false); }
  }

  async function togglePref(category: NotificationCategory, enabled: boolean) {
    if (page.kind !== "ready") return;
    setBusy(true); setNotice(null);
    try {
      const updated = await updateNotificationPreferences(organisationId, { [`${category === "incidents" ? "incidents" : category === "assignments" ? "assignments" : "health"}_enabled`]: enabled } as Parameters<typeof updateNotificationPreferences>[1], page.csrf);
      setPrefs(updated);
      setNotice("Notification preferences saved.");
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) { setReloadToken((v) => v + 1); return; }
      setNotice(errorMessage(error));
    } finally { setBusy(false); }
  }

  if (page.kind === "loading") return (<main className="inventory-page"><LoadingState label="Loading notifications..." /></main>);
  if (page.kind === "signedOut") return (
    <main className="inventory-page"><section className="inventory-gate">
      <p className="eyebrow">UTS OPSPILOT</p><h1>Sign in to view notifications</h1>
      <p>Your session is not active. Sign in through your organisation provider.</p>
      <a className="primary-button" href="/api/v1/auth/oidc/start">Continue to sign in</a>
      <Link className="inventory-text-link" href="/">Back to organizations</Link>
    </section></main>);
  if (page.kind === "denied") return (
    <main className="inventory-page"><section className="inventory-gate">
      <p className="eyebrow">UTS OPSPILOT</p><h1>Access denied</h1>
      <p>You do not have permission to view notifications for this organisation.</p>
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
      <p className="eyebrow">UTS OPSPILOT</p><h1>Notifications unavailable</h1><p>{page.message}</p>
      <button type="button" className="secondary-button" onClick={() => setReloadToken((v) => v + 1)}>Try again</button>
    </section></main>);

  return (
    <main className="inventory-page">
      <Link className="inventory-back-link" href={`/organisations/${organisationId}/overview`}>Operations overview</Link>
      <header className="inventory-header">
        <div>
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Notifications</h1>
          <p className="inventory-subtitle">Operational updates for you in {page.access.name}. Unread: {unreadTotal}</p>
        </div>
        <nav className="inventory-header-actions" aria-label="Workspace">
          <Link className="secondary-button" href={`/organisations/${organisationId}/incidents`}>Incidents</Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/reports`}>Reports</Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/integrations`}>Integrations</Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/onboarding`}>Onboarding</Link>
          <button type="button" className="primary-button" onClick={handleReadAll} disabled={busy || unreadTotal === 0}>Mark all read</button>
        </nav>
      </header>
      {notice ? <p role="status">{notice}</p> : null}
      <section aria-label="Notification preferences">
        <h2>Preferences</h2>
        {CATEGORIES.map((c) => (
          <label key={c.value}>
            <input type="checkbox" checked={prefs ? Boolean(prefs[c.key]) : true} disabled={busy} onChange={(e) => void togglePref(c.value, e.target.checked)} /> {c.label}
          </label>
        ))}
      </section>
      <label>
        <input type="checkbox" checked={unreadOnly} onChange={(e) => { setUnreadOnly(e.target.checked); setOffset(0); }} /> Unread only
      </label>
      {listState === "loading" ? <LoadingState label="Loading notifications..." /> : null}
      {listState === "error" ? <ErrorState message={listError} onRetry={() => void loadList()} /> : null}
      {listState === "ready" && items.length === 0 ? (
        <EmptyState title="No notifications">You have no notifications{unreadOnly ? " that are unread" : ""} yet. Incident and service-health updates will appear here.</EmptyState>
      ) : null}
      {listState === "ready" && items.length > 0 ? (
        <ul className="inventory-list">
          {items.map((n) => (
            <li key={n.id} data-read={n.read_at ? "true" : "false"}>
              <strong>{n.title}</strong>{" "}
              <span>{notificationEventLabel(n.event_type)}</span>
              <p>{n.message}</p>
              <p>
                {formatWhen(n.created_at)}
                {n.incident_reference ? <> - <Link href={`/organisations/${organisationId}/incidents`}>{n.incident_reference}</Link></> : null}
                {n.service_name ? <> - {n.service_name} ({n.service_identifier})</> : null}
              </p>
              {!n.read_at ? (
                <button type="button" className="secondary-button" disabled={busy} onClick={() => void handleRead(n.id)}>Mark read</button>
              ) : <span>Read</span>}
            </li>
          ))}
        </ul>
      ) : null}
      <div>
        <button type="button" className="secondary-button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Previous</button>
        <span> Page {Math.floor(offset / PAGE_SIZE) + 1} - {total} total</span>
        <button type="button" className="secondary-button" disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</button>
      </div>
    </main>
  );
}
