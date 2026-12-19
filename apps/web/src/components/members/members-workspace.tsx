"use client";

/* eslint-disable @next/next/no-html-link-for-pages -- OIDC start is a server-side redirect route, not a Next.js page */

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";

import {
  ApiError,
  errorMessage,
  fetchOrganisation,
  fetchSession,
  updateOrganisation,
  type OrganisationDetails,
} from "@/lib/inventory";

import { MemberPanel } from "./member-panel";

type PageState =
  | { kind: "loading" }
  | { kind: "signedOut" }
  | { kind: "denied" }
  | { kind: "notFound" }
  | { kind: "unavailable"; message: string }
  | { kind: "ready"; organisation: OrganisationDetails; csrf: string };

const ORGANISATION_ID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const ROLE_LABELS: Record<string, string> = {
  owner: "Owner",
  admin: "Admin",
  member: "Member",
  viewer: "Viewer",
};

export function MembersWorkspace({
  organisationId,
}: {
  organisationId: string;
}) {
  const [page, setPage] = useState<PageState>({ kind: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [orgName, setOrgName] = useState("");
  const [orgNameError, setOrgNameError] = useState<string | null>(null);
  const [orgSaving, setOrgSaving] = useState(false);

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
          const organisation = await fetchOrganisation(
            organisationId,
            controller.signal,
          );
          if (controller.signal.aborted) return;
          if (!organisation.permissions.includes("members.read")) {
            setPage({ kind: "denied" });
            return;
          }
          setOrgName(organisation.name);
          setPage({ kind: "ready", organisation, csrf: session.csrf_token });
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
            if (error.status === 404) {
              setPage({ kind: "notFound" });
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

  function handleAccessLost() {
    setReloadToken((value) => value + 1);
  }

  async function submitOrganisationName(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (page.kind !== "ready") return;
    const trimmed = orgName.trim();
    if (!trimmed) {
      setOrgNameError("Enter an organisation name.");
      return;
    }
    setOrgSaving(true);
    setOrgNameError(null);
    try {
      const updated = await updateOrganisation(
        organisationId,
        { name: trimmed },
        page.csrf,
      );
      setPage({ kind: "ready", organisation: updated, csrf: page.csrf });
      setOrgName(updated.name);
      setNotice("Organisation name updated.");
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        handleAccessLost();
        return;
      }
      setOrgNameError(errorMessage(error));
    } finally {
      setOrgSaving(false);
    }
  }

  if (page.kind === "loading") {
    return (
      <main className="inventory-page">
        <p className="inventory-loading" role="status">
          Loading organisation access…
        </p>
      </main>
    );
  }

  if (page.kind === "signedOut") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate" aria-labelledby="members-signin-title">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1 id="members-signin-title">Sign in to manage members</h1>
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
        <section className="inventory-gate" aria-labelledby="members-denied-title">
          <p className="eyebrow">ACCESS DENIED</p>
          <h1 id="members-denied-title">Members are not available</h1>
          <p>
            Your role does not include permission to view organisation members.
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
        <section className="inventory-gate" aria-labelledby="members-notfound-title">
          <p className="eyebrow">NOT FOUND</p>
          <h1 id="members-notfound-title">Organisation not found</h1>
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
        <section className="inventory-gate" aria-labelledby="members-error-title">
          <p className="eyebrow">TEMPORARILY UNAVAILABLE</p>
          <h1 id="members-error-title">We could not load members</h1>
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

  const { organisation, csrf } = page;
  const canInvite = organisation.permissions.includes("members.invite");
  const canManage = organisation.permissions.includes("members.manage");
  const canManageOrganisation = organisation.permissions.includes(
    "organisation.manage",
  );
  const roleLabel = ROLE_LABELS[organisation.role] ?? organisation.role;

  return (
    <main className="inventory-page">
      <Link className="inventory-back-link" href={`/organisations/${organisationId}/overview`}>
        ← Operations overview
      </Link>

      <header className="inventory-header">
        <div>
          <p className="eyebrow">ORGANISATION</p>
          <h1>{organisation.name}</h1>
          <p>
            Role: <strong>{roleLabel}</strong> · Members and access
          </p>
        </div>
        <nav className="organisation-nav" aria-label="Organisation sections">
          <Link
            className="secondary-button"
            href={`/organisations/${organisationId}/inventory`}
          >
            Inventory
          </Link>
          <Link
            className="secondary-button"
            href={`/organisations/${organisationId}/audit`}
          >
            Audit trail
          </Link>
          <Link
            className="secondary-button"
            href={`/organisations/${organisationId}/onboarding`}
          >
            Onboarding
          </Link>
        </nav>
      </header>

      <div className="inventory-announcement" role="status" aria-live="polite">
        {notice}
      </div>

      <section className="inventory-panel" aria-labelledby="organisation-heading">
        <div className="inventory-panel-header">
          <div>
            <h2 id="organisation-heading">Organisation details</h2>
            <p>Slug: {organisation.slug}</p>
          </div>
        </div>
        {canManageOrganisation ? (
          <form
            className="inventory-form"
            aria-label="Update organisation name"
            onSubmit={submitOrganisationName}
            noValidate
          >
            <div className="inventory-field">
              <label htmlFor="organisation-name">Organisation name</label>
              <input
                id="organisation-name"
                name="name"
                value={orgName}
                maxLength={120}
                required
                aria-invalid={orgNameError ? true : undefined}
                aria-describedby={
                  orgNameError ? "organisation-name-error" : undefined
                }
                onChange={(event) => {
                  setOrgName(event.target.value);
                  setOrgNameError(null);
                }}
              />
              {orgNameError ? (
                <p id="organisation-name-error" className="inventory-field-error">
                  {orgNameError}
                </p>
              ) : null}
            </div>
            <div className="inventory-form-actions">
              <button type="submit" className="primary-button" disabled={orgSaving}>
                {orgSaving ? "Saving…" : "Save name"}
              </button>
            </div>
          </form>
        ) : (
          <p>Only the organisation owner can rename this organisation.</p>
        )}
      </section>

      <MemberPanel
        organisationId={organisationId}
        csrf={csrf}
        actorRole={organisation.role}
        canInvite={canInvite}
        canManage={canManage}
        onNotify={setNotice}
        onAccessLost={handleAccessLost}
      />
    </main>
  );
}
