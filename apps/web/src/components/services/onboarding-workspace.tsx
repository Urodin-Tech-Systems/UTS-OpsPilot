"use client";

/* eslint-disable @next/next/no-html-link-for-pages -- OIDC start is a server-side redirect route, not a Next.js page */

import Link from "next/link";
import { useEffect, useState } from "react";

import {
  ApiError,
  errorMessage,
  fetchSession,
} from "@/lib/inventory";
import {
  completeOnboarding,
  fetchOnboarding,
  reopenOnboarding,
  type OnboardingResponse,
  type OnboardingState,
  type OnboardingStep,
} from "@/lib/onboarding";
import { EmptyState, LoadingState } from "@/components/inventory/inventory-ui";

type PageState =
  | { kind: "loading" }
  | { kind: "signedOut" }
  | { kind: "denied" }
  | { kind: "notFound" }
  | { kind: "unavailable"; message: string }
  | { kind: "ready"; csrf: string };

const ORGANISATION_ID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const STATE_LABELS: Record<OnboardingState, string> = {
  not_started: "Not started",
  in_progress: "In progress",
  ready: "Ready to complete",
  complete: "Complete",
  needs_attention: "Needs attention",
};

const STATE_DESCRIPTIONS: Record<OnboardingState, string> = {
  not_started: "Begin configuring your workspace to prepare for operations.",
  in_progress: "Some required steps are complete. Continue the remaining steps.",
  ready: "All required steps are complete. You can mark onboarding as complete.",
  complete: "Onboarding is complete. Your workspace is operationally ready.",
  needs_attention: "Required steps have become incomplete since completion. Review and update.",
};

const STATE_BADGE_CLASS: Record<OnboardingState, string> = {
  not_started: "inventory-badge-archived",
  in_progress: "inventory-badge-warning",
  ready: "inventory-badge-invited",
  complete: "inventory-badge-active",
  needs_attention: "inventory-badge-error",
};

const STATUS_BADGE_CLASS: Record<string, string> = {
  complete: "inventory-badge-active",
  pending: "inventory-badge-warning",
  blocked: "inventory-badge-error",
};

const STATUS_LABELS: Record<string, string> = {
  complete: "Complete",
  pending: "Pending",
  blocked: "Blocked",
};

export function OnboardingWorkspace({ organisationId }: { organisationId: string }) {
  const [page, setPage] = useState<PageState>({ kind: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [onboarding, setOnboarding] = useState<OnboardingResponse | null>(null);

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
          const onboardingData = await fetchOnboarding(
            organisationId,
            controller.signal,
          );
          if (controller.signal.aborted) return;
          setOnboarding(onboardingData);
          setPage({ kind: "ready", csrf: session.csrf_token });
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
          if (error instanceof ApiError && error.status === 404) {
            setPage({ kind: "notFound" });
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

  async function handleComplete() {
    if (page.kind !== "ready" || !onboarding) return;
    if (!onboarding.ready) {
      setNotice("Cannot complete: not all required steps are satisfied.");
      return;
    }
    setBusy(true);
    try {
      const result = await completeOnboarding(organisationId, page.csrf);
      setOnboarding(result);
      setNotice("Onboarding marked as complete.");
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        setReloadToken((v) => v + 1);
        return;
      }
      if (error instanceof ApiError && error.status === 409) {
        setNotice("Onboarding is not ready. All required steps must be complete.");
        return;
      }
      setNotice(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function handleReopen() {
    if (page.kind !== "ready" || !onboarding) return;
    setBusy(true);
    try {
      const result = await reopenOnboarding(organisationId, page.csrf);
      setOnboarding(result);
      setNotice("Onboarding reopened. You can review and complete again when ready.");
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        setReloadToken((v) => v + 1);
        return;
      }
      setNotice(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  if (page.kind === "loading") {
    return (
      <main className="inventory-page">
        <p className="inventory-loading" role="status">
          Loading onboarding status...
        </p>
      </main>
    );
  }
  if (page.kind === "signedOut") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Sign in to view onboarding</h1>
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
        <section className="inventory-gate">
          <p className="eyebrow">ACCESS DENIED</p>
          <h1>Onboarding is not available</h1>
          <p>You do not have an active membership for this organisation.</p>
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
          <h1>We could not load onboarding</h1>
          <p role="alert">{page.message}</p>
          <button
            type="button"
            className="primary-button"
            onClick={() => setReloadToken((v) => v + 1)}
          >
            Try again
          </button>
        </section>
      </main>
    );
  }

  if (!onboarding) {
    return (
      <main className="inventory-page">
        <LoadingState label="Loading onboarding data..." />
      </main>
    );
  }

  const roleLabel =
    { owner: "Owner", admin: "Admin", member: "Member", viewer: "Viewer" }[
      onboarding.role
    ] ?? onboarding.role;
  const canManage = onboarding.permissions.includes("organisation.manage");
  const stateLabel = STATE_LABELS[onboarding.state];
  const stateDescription =
    onboarding.state === "ready" && !canManage
      ? "All required steps are complete. An organisation owner can mark onboarding as complete."
      : STATE_DESCRIPTIONS[onboarding.state];

  const requiredSteps = onboarding.steps.filter((s) => s.required);
  const recommendedSteps = onboarding.steps.filter((s) => !s.required);

  return (
    <main className="inventory-page">
      <Link className="inventory-back-link" href={`/organisations/${organisationId}/overview`}>
        ← Operations overview
      </Link>
      <header className="inventory-header">
        <div>
          <p className="eyebrow">CUSTOMER ONBOARDING</p>
          <h1>{onboarding.name}</h1>
          <p>
            Role: <strong>{roleLabel}</strong> · Operational readiness status
          </p>
        </div>
        <nav className="organisation-nav" aria-label="Organisation sections">
          <Link className="secondary-button" href={`/organisations/${organisationId}/inventory`}>
            Inventory
          </Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/services`}>
            Services
          </Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/members`}>
            Members
          </Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/email`}>
            Email
          </Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/integrations`}>
            Integrations
          </Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/audit`}>
            Audit trail
          </Link>
        </nav>
      </header>

      <div className="inventory-announcement" role="status" aria-live="polite">
        {notice}
      </div>

      <section className="inventory-panel" aria-labelledby="onboarding-status">
        <div className="inventory-panel-header">
          <h2 id="onboarding-status">Onboarding status</h2>
        </div>
        <div className="onboarding-status-card">
          <div className="onboarding-state">
            <span className={`onboarding-state-badge ${STATE_BADGE_CLASS[onboarding.state]}`}>
              {stateLabel}
            </span>
            <p className="onboarding-state-description">{stateDescription}</p>
          </div>
          <div className="onboarding-progress">
            <div className="onboarding-progress-row">
              <span>Required steps</span>
              <strong>
                {onboarding.required_complete} / {onboarding.required_total}
              </strong>
            </div>
            <div className="onboarding-progress-row">
              <span>Recommended steps</span>
              <strong>
                {onboarding.recommended_complete} / {onboarding.recommended_total}
              </strong>
            </div>
          </div>
          {onboarding.completed_at && (
            <div className="onboarding-completion">
              <p>
                Completed on{" "}
                {new Date(onboarding.completed_at).toLocaleString()} by{" "}
                <strong>{onboarding.completed_by_name}</strong>
                {onboarding.completion_stale && (
                  <span className="onboarding-stale-indicator">
                    ⚠ Configuration has changed since completion
                  </span>
                )}
              </p>
            </div>
          )}
        </div>

        <div className="onboarding-actions">
          {onboarding.state === "ready" && canManage && (
            <button
              type="button"
              className="primary-button"
              onClick={handleComplete}
              disabled={busy}
            >
              {busy ? "Completing..." : "Mark onboarding complete"}
            </button>
          )}
          {onboarding.state === "complete" && canManage && (
            <button
              type="button"
              className="secondary-button"
              onClick={handleReopen}
              disabled={busy}
            >
              {busy ? "Reopening..." : "Reopen onboarding"}
            </button>
          )}
          {onboarding.state === "needs_attention" && canManage && (
            <p className="onboarding-hint">
              Required steps have become incomplete. Review the steps below and{" "}
              <button
                type="button"
                className="link-button"
                onClick={handleReopen}
                disabled={busy}
              >
                reopen onboarding
              </button>{" "}
              after addressing them.
            </p>
          )}
        </div>
      </section>

      <section className="inventory-panel" aria-labelledby="required-steps">
        <h2 id="required-steps">Required steps</h2>
        {requiredSteps.length === 0 ? (
          <EmptyState title="No required steps defined">All required steps are configured.</EmptyState>
        ) : (
          <ul className="onboarding-steps-list">
            {requiredSteps.map((step) => (
              <OnboardingStepItem key={step.key} step={step} />
            ))}
          </ul>
        )}
      </section>

      <section className="inventory-panel" aria-labelledby="recommended-steps">
        <h2 id="recommended-steps">Recommended steps</h2>
        {recommendedSteps.length === 0 ? (
          <EmptyState title="No recommended steps defined">All recommended steps are configured.</EmptyState>
        ) : (
          <ul className="onboarding-steps-list">
            {recommendedSteps.map((step) => (
              <OnboardingStepItem key={step.key} step={step} />
            ))}
          </ul>
        )}
      </section>
    </main>
  );
}

function OnboardingStepItem({ step }: { step: OnboardingStep }) {
  const badgeClass = STATUS_BADGE_CLASS[step.status] || "inventory-badge-warning";
  const statusLabel = STATUS_LABELS[step.status] || step.status;

  return (
    <li className="onboarding-step-item">
      <div className="onboarding-step-content">
        <div className="onboarding-step-header">
          <h3>{step.title}</h3>
          <span className={`inventory-badge ${badgeClass}`}>{statusLabel}</span>
        </div>
        <p className="onboarding-step-description">{step.description}</p>
        {step.detail && (
          <p className="onboarding-step-detail">{step.detail}</p>
        )}
        {step.blocked_reason && (
          <p className="onboarding-step-blocked" role="alert">
            Blocked: {step.blocked_reason}
          </p>
        )}
        {step.can_action && step.action_label && step.action_path && (
          <Link className="onboarding-step-action" href={step.action_path}>
            {step.action_label} →
          </Link>
        )}
      </div>
    </li>
  );
}
