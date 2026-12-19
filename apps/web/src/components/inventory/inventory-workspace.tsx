"use client";

/* eslint-disable @next/next/no-html-link-for-pages -- OIDC start is a server-side redirect route, not a Next.js page */

import Link from "next/link";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";

import {
  ApiError,
  errorMessage,
  fetchInventoryAccess,
  fetchSession,
  listNotifications,
  type InventoryAccess,
} from "@/lib/inventory";

import { AssetPanel } from "./asset-panel";
import { SitePanel } from "./site-panel";

type PageState =
  | { kind: "loading" }
  | { kind: "signedOut" }
  | { kind: "denied" }
  | { kind: "notFound" }
  | { kind: "unavailable"; message: string }
  | { kind: "ready"; access: InventoryAccess; csrf: string };

type Tab = "sites" | "assets";

const ORGANISATION_ID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const ROLE_LABELS: Record<string, string> = {
  owner: "Owner",
  admin: "Admin",
  member: "Member",
  viewer: "Viewer",
};

export function InventoryWorkspace({ organisationId }: { organisationId: string }) {
  const [page, setPage] = useState<PageState>({ kind: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [tab, setTab] = useState<Tab>("sites");
  const [siteVersion, setSiteVersion] = useState(0);
  const [unreadCount, setUnreadCount] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const sitesTabRef = useRef<HTMLButtonElement>(null);
  const assetsTabRef = useRef<HTMLButtonElement>(null);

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
            message:
              "Your session is missing a security token. Refresh the page to continue.",
          });
          return;
        }

        try {
          const access = await fetchInventoryAccess(
            organisationId,
            controller.signal,
          );
          if (controller.signal.aborted) return;
          if (!access.permissions.includes("inventory.read")) {
            setPage({ kind: "denied" });
            return;
          }
          setPage({ kind: "ready", access, csrf: session.csrf_token });
        } catch (error) {
          if (controller.signal.aborted) return;
          if (error instanceof ApiError) {
            if (error.status === 401) {
              setPage({ kind: "signedOut" });
              return;
            }
            if (error.status === 403) {
              setPage({ kind: "denied" });
              return;
            }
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
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(null), 6000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  // Unread notification indicator (MVP 2C). Best-effort: the badge simply
  // stays hidden if the endpoint is unavailable.
  useEffect(() => {
    if (page.kind !== "ready") return;
    const controller = new AbortController();
    void (async () => {
      try {
        const result = await listNotifications(organisationId, { unreadOnly: true, limit: 1 }, controller.signal);
        if (!controller.signal.aborted) setUnreadCount(result.unread_total);
      } catch {
        // Badge is optional chrome; ignore failures.
      }
    })();
    return () => controller.abort();
  }, [organisationId, page.kind]);

  // Stable callbacks: panels depend on these in useCallback/useEffect
  // chains, so a new identity on every workspace render (e.g. when a
  // notice is shown) would reload the panels and unmount local panel
  // state such as an open transfers history.
  const handleAccessLost = useCallback(() => {
    setReloadToken((value) => value + 1);
  }, []);

  const handleSitesChanged = useCallback(() => {
    setSiteVersion((value) => value + 1);
  }, []);

  function focusTab(next: Tab) {
    setTab(next);
    if (next === "sites") sitesTabRef.current?.focus();
    else assetsTabRef.current?.focus();
  }

  function onTabKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>) {
    if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
      event.preventDefault();
      focusTab(tab === "sites" ? "assets" : "sites");
    }
    if (event.key === "Home") {
      event.preventDefault();
      focusTab("sites");
    }
    if (event.key === "End") {
      event.preventDefault();
      focusTab("assets");
    }
  }

  if (page.kind === "loading") {
    return (
      <main className="inventory-page">
        <p className="inventory-loading" role="status">
          Loading inventory access…
        </p>
      </main>
    );
  }

  if (page.kind === "signedOut") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate" aria-labelledby="inventory-signin-title">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1 id="inventory-signin-title">Sign in to view inventory</h1>
          <p>Your session is not active. Sign in through your organisation provider.</p>
          <a className="primary-button" href="/api/v1/auth/oidc/start">
            Continue to sign in
          </a>
          <Link className="inventory-text-link" href="/">
            Back to organizations
          </Link>
        </section>
      </main>
    );
  }

  if (page.kind === "denied") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate" aria-labelledby="inventory-denied-title">
          <p className="eyebrow">ACCESS DENIED</p>
          <h1 id="inventory-denied-title">Inventory is not available</h1>
          <p>
            You do not have an active inventory membership for this organisation.
            Ask an administrator to review your access.
          </p>
          <Link className="primary-button" href="/">
            Back to organizations
          </Link>
        </section>
      </main>
    );
  }

  if (page.kind === "notFound") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate" aria-labelledby="inventory-notfound-title">
          <p className="eyebrow">NOT FOUND</p>
          <h1 id="inventory-notfound-title">Organisation not found</h1>
          <p>Check the organisation link and try again.</p>
          <Link className="primary-button" href="/">
            Back to organizations
          </Link>
        </section>
      </main>
    );
  }

  if (page.kind === "unavailable") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate" aria-labelledby="inventory-error-title">
          <p className="eyebrow">TEMPORARILY UNAVAILABLE</p>
          <h1 id="inventory-error-title">We could not load inventory</h1>
          <p role="alert">{page.message}</p>
          <button
            type="button"
            className="primary-button"
            onClick={() => setReloadToken((value) => value + 1)}
          >
            Try again
          </button>
          <Link className="inventory-text-link" href="/">
            Back to organizations
          </Link>
        </section>
      </main>
    );
  }

  const { access, csrf } = page;
  const canWrite = access.permissions.includes("inventory.write");
  const canManage = access.permissions.includes("inventory.manage");
  const roleLabel = ROLE_LABELS[access.role] ?? access.role;

  return (
    <main className="inventory-page">
      <Link className="inventory-back-link" href={`/organisations/${organisationId}/overview`}>
        ← Operations overview
      </Link>

      <header className="inventory-header">
        <div>
          <p className="eyebrow">INVENTORY</p>
          <h1>{access.name}</h1>
          <p>
            Role: <strong>{roleLabel}</strong> · Sites and infrastructure assets
          </p>
        </div>
        <nav className="organisation-nav" aria-label="Organisation sections">
          <Link
            className="secondary-button"
            href={`/organisations/${organisationId}/members`}
          >
            Members
          </Link>
          <Link
            className="secondary-button"
            href={`/organisations/${organisationId}/audit`}
          >
            Audit trail
          </Link>
          <Link
            className="secondary-button"
            href={`/organisations/${organisationId}/services`}
          >
            Services
          </Link>
          <Link
            className="secondary-button"
            href={`/organisations/${organisationId}/incidents`}
          >
            Incidents
          </Link>
          <Link
            className="secondary-button"
            href={`/organisations/${organisationId}/notifications`}
          >
            Notifications{unreadCount > 0 ? ` (${unreadCount} unread)` : ""}
          </Link>
          <Link
            className="secondary-button"
            href={`/organisations/${organisationId}/reports`}
          >
            Reports
          </Link>
          <Link
            className="secondary-button"
            href={`/organisations/${organisationId}/integrations`}
          >
            Integrations
          </Link>
          <Link
            className="secondary-button"
            href={`/organisations/${organisationId}/email`}
          >
            Email
          </Link>
          <Link
            className="secondary-button"
            href={`/organisations/${organisationId}/onboarding`}
          >
            Onboarding
          </Link>
        </nav>
      </header>

      <div className="inventory-tabs" role="tablist" aria-label="Inventory sections">
        <button
          ref={sitesTabRef}
          type="button"
          role="tab"
          id="inventory-tab-sites"
          aria-selected={tab === "sites"}
          aria-controls="inventory-panel-sites"
          tabIndex={tab === "sites" ? 0 : -1}
          onClick={() => setTab("sites")}
          onKeyDown={onTabKeyDown}
        >
          Sites
        </button>
        <button
          ref={assetsTabRef}
          type="button"
          role="tab"
          id="inventory-tab-assets"
          aria-selected={tab === "assets"}
          aria-controls="inventory-panel-assets"
          tabIndex={tab === "assets" ? 0 : -1}
          onClick={() => setTab("assets")}
          onKeyDown={onTabKeyDown}
        >
          Assets
        </button>
      </div>

      <div className="inventory-announcement" role="status" aria-live="polite">
        {notice}
      </div>

      <div
        role="tabpanel"
        id="inventory-panel-sites"
        aria-labelledby="inventory-tab-sites"
        hidden={tab !== "sites"}
      >
        <SitePanel
          organisationId={organisationId}
          csrf={csrf}
          canManage={canManage}
          onSitesChanged={handleSitesChanged}
          onNotify={setNotice}
          onAccessLost={handleAccessLost}
        />
      </div>

      <div
        role="tabpanel"
        id="inventory-panel-assets"
        aria-labelledby="inventory-tab-assets"
        hidden={tab !== "assets"}
      >
        <AssetPanel
          organisationId={organisationId}
          csrf={csrf}
          canWrite={canWrite}
          canManage={canManage}
          siteVersion={siteVersion}
          onNotify={setNotice}
          onAccessLost={handleAccessLost}
        />
      </div>
    </main>
  );
}
