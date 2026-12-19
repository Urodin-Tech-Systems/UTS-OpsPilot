"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type SessionState = {
  authenticated: boolean;
  account_id?: string;
  csrf_token?: string;
};

type Organisation = {
  id: string;
  name: string;
  role: string;
};

type OrganisationList = { items: Organisation[] };

type LogoutResponse = { status: string; logout_url?: string | null };

type LoadState<T> =
  | { status: "loading" }
  | { status: "error" }
  | { status: "ready"; data: T };

// The API returns an identity-provider end-session URL built from
// validated discovery metadata. Only navigate to it when it is a safe
// absolute URL (HTTPS anywhere, or HTTP on a loopback host for local
// development providers such as the demo Keycloak); anything else falls
// back to the public page so a malformed response cannot open-redirect.
function safeLogoutTarget(logoutUrl: string | null | undefined): string {
  if (!logoutUrl) return "/";
  try {
    const parsed = new URL(logoutUrl);
    if (parsed.protocol === "https:") return logoutUrl;
    if (
      parsed.protocol === "http:" &&
      ["localhost", "127.0.0.1", "::1"].includes(parsed.hostname)
    ) {
      return logoutUrl;
    }
  } catch {
    return "/";
  }
  return "/";
}

async function readJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { credentials: "same-origin", cache: "no-store" });
  if (!response.ok) throw new Error("Request failed");
  return (await response.json()) as T;
}

type AuthenticatedWorkspaceProps = {
  authError?: boolean;
};

export function AuthenticatedWorkspace({ authError = false }: AuthenticatedWorkspaceProps) {
  const [session, setSession] = useState<LoadState<SessionState>>({ status: "loading" });
  const [organisations, setOrganisations] = useState<LoadState<OrganisationList>>({ status: "loading" });
  const [signingOut, setSigningOut] = useState(false);

  useEffect(() => {
    let active = true;
    void readJson<SessionState>("/api/v1/auth/session")
      .then(async (data) => {
        if (!active) return;
        setSession({ status: "ready", data });
        if (data.authenticated) {
          try {
            const result = await readJson<OrganisationList>("/api/v1/me/organisations");
            if (active) setOrganisations({ status: "ready", data: result });
          } catch {
            if (active) setOrganisations({ status: "error" });
          }
        } else if (active) {
          setOrganisations({ status: "ready", data: { items: [] } });
        }
      })
      .catch(() => {
        if (active) {
          setSession({ status: "error" });
          setOrganisations({ status: "error" });
        }
      });
    return () => { active = false; };
  }, []);

  async function signOut() {
    if (session.status !== "ready" || !session.data.csrf_token) return;
    setSigningOut(true);
    try {
      const response = await fetch("/api/v1/auth/logout", {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": session.data.csrf_token },
      });
      if (!response.ok) throw new Error("Sign out failed");
      const data = (await response.json().catch(() => null)) as LogoutResponse | null;
      // Top-level navigation (not fetch) so the identity provider can
      // terminate its SSO session and redirect back to the public page.
      window.location.assign(safeLogoutTarget(data?.logout_url));
    } catch {
      setSigningOut(false);
      setSession({ status: "error" });
    }
  }

  if (session.status === "loading") {
    return <main className="auth-page" aria-busy="true"><p role="status">Checking your session…</p></main>;
  }
  if (session.status === "error") {
    return <main className="auth-page"><section className="auth-card"><p className="eyebrow">OPSPILOT WORKSPACE</p><h1>Service temporarily unavailable</h1><p>We could not check your session. Try again shortly.</p><button className="primary-button" onClick={() => window.location.reload()}>Try again</button></section></main>;
  }
  if (!session.data.authenticated) {
    return (
      <main className="auth-page">
        <section className="auth-card">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Your operations workspace</h1>
          {authError && (
            <p className="error-message" role="alert">
              We could not sign you in. Your account may be disabled or not yet
              provisioned. Contact your organization administrator.
            </p>
          )}
          <p>
            Sign in through your organization’s approved identity provider to
            continue.
          </p>
          {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- OIDC start is a server redirect, not a Next.js page */}
          <a className="primary-button" href="/api/v1/auth/oidc/start">
            Continue to sign in
          </a>
          <p className="auth-note">Access is provisioned by an OpsPilot operator.</p>
        </section>
      </main>
    );
  }

  return (
    <main className="auth-page">
      <section className="workspace-card" aria-labelledby="workspace-title">
        <header className="workspace-header">
          <div><p className="eyebrow">UTS OPSPILOT</p><h1 id="workspace-title">Your organizations</h1><p>Choose from the organizations linked to your account.</p></div>
          <button className="secondary-button" onClick={signOut} disabled={signingOut}>{signingOut ? "Signing out…" : "Sign out"}</button>
        </header>
        {organisations.status === "loading" && <p role="status">Loading organizations…</p>}
        {organisations.status === "error" && <p className="error-message" role="alert">We could not load your organizations. Reload to try again.</p>}
        {organisations.status === "ready" && organisations.data.items.length === 0 && <div className="empty-state"><h2>No organization access yet</h2><p>Your account is signed in, but an operator must grant organization membership before you can use OpsPilot.</p></div>}
        {organisations.status === "ready" && organisations.data.items.length > 0 && <ul className="organisation-list">{organisations.data.items.map((organisation) => <li key={organisation.id}><Link className="organisation-link" href={`/organisations/${organisation.id}/overview`}><span className="org-avatar" aria-hidden="true">{organisation.name.slice(0, 1).toUpperCase()}</span><span className="org-copy"><strong>{organisation.name}</strong><small>{organisation.role}</small></span><span className="org-open" aria-hidden="true">Open operations →</span></Link></li>)}</ul>}
        <p className="workspace-footnote">Organization membership and access are checked by the OpsPilot service.</p>
      </section>
    </main>
  );
}
