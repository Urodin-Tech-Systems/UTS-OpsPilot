"use client";

/* eslint-disable @next/next/no-html-link-for-pages -- OIDC start is a server-side redirect route, not a Next.js page */

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  createAutomationRule,
  createIntegration,
  disableAutomationRule,
  disableIntegration,
  enableAutomationRule,
  enableIntegration,
  errorMessage,
  fetchAutomationsAccess,
  fetchIntegrationsAccess,
  fetchSession,
  listAllAutomationExecutions,
  listInboundDeliveries,
  listIntegrations,
  listOutboundDeliveries,
  listAutomationRules,
  processOutboundDeliveries,
  retryOutboundDelivery,
  rotateIntegrationSecret,
  type AutomationExecution,
  type AutomationRule,
  type InboundDelivery,
  type Integration,
  type IntegrationType,
  type OutboundDelivery,
} from "@/lib/inventory";
import { EmptyState, ErrorState, LoadingState } from "@/components/inventory/inventory-ui";

type PageState =
  | { kind: "loading" }
  | { kind: "signedOut" }
  | { kind: "denied" }
  | { kind: "notFound" }
  | { kind: "unavailable"; message: string }
  | { kind: "ready"; permissions: string[]; csrf: string };

const ORGANISATION_ID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const SUPPORTED_EVENTS = [
  "incident.created",
  "incident.acknowledged",
  "incident.assigned",
  "incident.severity_changed",
  "incident.resolved",
  "incident.reopened",
  "incident.closed",
  "service.health_changed",
  "integration.event",
  "monitoring.event",
] as const;

const SEVERITIES = ["low", "medium", "high", "critical"] as const;
const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function formatWhen(value: string | null): string {
  if (!value) return "-";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export function IntegrationsWorkspace({ organisationId }: { organisationId: string }) {
  const [page, setPage] = useState<PageState>({ kind: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [integrations, setIntegrations] = useState<Integration[]>([]);
  const [inbound, setInbound] = useState<InboundDelivery[]>([]);
  const [outbound, setOutbound] = useState<OutboundDelivery[]>([]);
  const [rules, setRules] = useState<AutomationRule[]>([]);
  const [executions, setExecutions] = useState<AutomationExecution[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [oneTimeSecret, setOneTimeSecret] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [type, setType] = useState<IntegrationType>("inbound_webhook");
  const [url, setUrl] = useState("");
  const [events, setEvents] = useState<string[]>(["incident.created"]);

  const [ruleName, setRuleName] = useState("");
  const [ruleDesc, setRuleDesc] = useState("");
  const [trigger, setTrigger] = useState<string>("incident.created");
  const [action, setAction] = useState<string>("create_incident");
  const [condSeverities, setCondSeverities] = useState<string[]>([]);
  const [condServiceId, setCondServiceId] = useState("");
  const [titlePrefix, setTitlePrefix] = useState("");
  const [actionSeverity, setActionSeverity] = useState("");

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
        const permissions = new Set<string>();
        let forbidden = 0;
        let lastError: unknown = null;
        try {
          const access = await fetchIntegrationsAccess(organisationId, controller.signal);
          access.permissions.forEach((p) => permissions.add(p));
        } catch (err) {
          lastError = err;
          if (err instanceof ApiError && err.status === 403) forbidden += 1;
        }
        try {
          const access = await fetchAutomationsAccess(organisationId, controller.signal);
          access.permissions.forEach((p) => permissions.add(p));
        } catch (err) {
          lastError = err;
          if (err instanceof ApiError && err.status === 403) forbidden += 1;
        }
        if (controller.signal.aborted) return;
        if (permissions.size === 0) {
          if (forbidden === 2) setPage({ kind: "denied" });
          else if (lastError instanceof ApiError && lastError.status === 401)
            setPage({ kind: "signedOut" });
          else setPage({ kind: "unavailable", message: errorMessage(lastError ?? undefined) });
          return;
        }
        setPage({ kind: "ready", permissions: [...permissions], csrf: session.csrf_token });
      } catch (err) {
        if (controller.signal.aborted) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        setPage({ kind: "unavailable", message: errorMessage(err) });
      }
    })();
    return () => controller.abort();
  }, [organisationId, reloadToken]);

  const load = useCallback(async () => {
    setState("loading");
    try {
      const [ints, inb, outb, rls, execs] = await Promise.all([
        listIntegrations(organisationId),
        listInboundDeliveries(organisationId),
        listOutboundDeliveries(organisationId),
        listAutomationRules(organisationId),
        listAllAutomationExecutions(organisationId),
      ]);
      setIntegrations(ints.items);
      setInbound(inb.items);
      setOutbound(outb.items);
      setRules(rls.items);
      setExecutions(execs.items);
      setState("ready");
    } catch (err) {
      setError(errorMessage(err));
      setState("error");
    }
  }, [organisationId]);

  useEffect(() => {
    if (page.kind === "ready") void load();
  }, [page.kind, load]);

  async function act(fn: () => Promise<unknown>, ok: string) {
    setBusy(true);
    setNotice(null);
    try {
      await fn();
      setNotice(ok);
      await load();
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        setReloadToken((v) => v + 1);
        return;
      }
      setNotice(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (page.kind === "loading")
    return (
      <main className="inventory-page">
        <p className="inventory-loading" role="status">
          Loading integrations access…
        </p>
      </main>
    );
  if (page.kind === "signedOut")
    return (
      <main className="inventory-page">
        <section className="inventory-gate">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Sign in to view integrations</h1>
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
  if (page.kind === "denied")
    return (
      <main className="inventory-page">
        <section className="inventory-gate">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Access denied</h1>
          <p>You do not have permission to view integrations for this organisation.</p>
          <Link className="inventory-text-link" href="/">
            Back to organizations
          </Link>
        </section>
      </main>
    );
  if (page.kind === "notFound")
    return (
      <main className="inventory-page">
        <section className="inventory-gate">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Organisation not found</h1>
          <p>The organisation in this address is not valid.</p>
          <Link className="inventory-text-link" href="/">
            Back to organizations
          </Link>
        </section>
      </main>
    );
  if (page.kind === "unavailable")
    return (
      <main className="inventory-page">
        <section className="inventory-gate">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Integrations unavailable</h1>
          <p>{page.message}</p>
          <button
            type="button"
            className="secondary-button"
            onClick={() => setReloadToken((v) => v + 1)}
          >
            Try again
          </button>
        </section>
      </main>
    );

  const csrf = page.csrf;
  const canWriteIntegrations = page.permissions.includes("integrations.write");
  const canReadIntegrations = page.permissions.includes("integrations.read");
  const canWriteAutomations = page.permissions.includes("automations.write");
  const canReadAutomations = page.permissions.includes("automations.read");

  async function handleCreateIntegration(e: React.FormEvent) {
    e.preventDefault();
    setNotice(null);
    const config =
      type === "outbound_webhook" ? { url: url.trim(), events } : undefined;
    if (type === "outbound_webhook" && !url.trim()) {
      setNotice("Enter a destination URL for the outbound webhook.");
      return;
    }
    setBusy(true);
    try {
      const created = await createIntegration(
        organisationId,
        { name: name.trim(), description: description.trim(), type, config },
        csrf,
      );
      if (created.secret) setOneTimeSecret(created.secret);
      setName("");
      setDescription("");
      setUrl("");
      setNotice("Integration created. Copy the secret now — it is shown only once.");
      await load();
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        setReloadToken((v) => v + 1);
        return;
      }
      setNotice(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleRotate(id: string) {
    setBusy(true);
    setNotice(null);
    try {
      const rotated = await rotateIntegrationSecret(organisationId, id, csrf);
      if (rotated.secret) setOneTimeSecret(rotated.secret);
      setNotice("Secret rotated. Copy the new secret now — the old one no longer works.");
      await load();
    } catch (err) {
      setNotice(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateRule(e: React.FormEvent) {
    e.preventDefault();
    setNotice(null);
    if (condServiceId.trim() && !UUID_PATTERN.test(condServiceId.trim())) {
      setNotice("Service ID condition must be a valid UUID, or leave it blank.");
      return;
    }
    const conditions: Record<string, unknown> = {};
    if (condSeverities.length) conditions.severity_in = condSeverities;
    if (condServiceId.trim()) conditions.service_id = condServiceId.trim();
    const actionConfig: Record<string, unknown> = {};
    if (action === "create_incident") {
      if (actionSeverity) actionConfig.severity = actionSeverity;
      if (titlePrefix.trim()) actionConfig.title_prefix = titlePrefix.trim();
    }
    setBusy(true);
    try {
      await createAutomationRule(
        organisationId,
        {
          name: ruleName.trim(),
          description: ruleDesc.trim(),
          trigger_event_type: trigger,
          conditions,
          action_type: action,
          action_config: actionConfig,
        },
        csrf,
      );
      setRuleName("");
      setRuleDesc("");
      setNotice("Automation rule created.");
      await load();
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        setReloadToken((v) => v + 1);
        return;
      }
      setNotice(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="inventory-page">
      <Link className="inventory-back-link" href={`/organisations/${organisationId}/overview`}>
        Operations overview
      </Link>
      <header className="inventory-header">
        <div>
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Integrations &amp; automation</h1>
          <p className="inventory-subtitle">
            Webhook connections and controlled automation rules for this organisation.
          </p>
        </div>
        <nav className="inventory-header-actions" aria-label="Workspace">
          <Link className="secondary-button" href={`/organisations/${organisationId}/services`}>
            Services
          </Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/incidents`}>
            Incidents
          </Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/notifications`}>
            Notifications
          </Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/onboarding`}>
            Onboarding
          </Link>
        </nav>
      </header>
      {notice ? <p role="status">{notice}</p> : null}
      {oneTimeSecret ? (
        <section className="inventory-panel" aria-label="New integration secret">
          <h2>New secret (shown once)</h2>
          <p>Store this securely now. It will not be shown again.</p>
          <code>{oneTimeSecret}</code>{" "}
          <button type="button" className="secondary-button" onClick={() => setOneTimeSecret(null)}>
            Dismiss
          </button>
        </section>
      ) : null}
      {state === "loading" ? <LoadingState label="Loading integrations…" /> : null}
      {state === "error" ? <ErrorState message={error} onRetry={() => void load()} /> : null}

      {canReadIntegrations ? (
        <section className="inventory-panel" aria-labelledby="integrations-title">
          <h2 id="integrations-title">Integrations</h2>
          {canWriteIntegrations ? (
            <form className="inventory-form" onSubmit={(e) => void handleCreateIntegration(e)}>
              <div className="inventory-form-heading">
                <h3>New integration</h3>
                <p>
                  Inbound integrations receive signed events at POST /api/v1/integrations/inbound.
                  Outbound integrations send subscribed operational events to a validated public
                  HTTPS destination.
                </p>
              </div>
              <div className="inventory-form-grid">
                <div className="inventory-field">
                  <label htmlFor="int-name">Name</label>
                  <input
                    id="int-name"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    required
                    maxLength={120}
                  />
                </div>
                <div className="inventory-field">
                  <label htmlFor="int-type">Type</label>
                  <select
                    id="int-type"
                    value={type}
                    onChange={(e) => setType(e.target.value as IntegrationType)}
                  >
                    <option value="inbound_webhook">Inbound webhook</option>
                    <option value="outbound_webhook">Outbound webhook</option>
                  </select>
                </div>
                <div className="inventory-field">
                  <label htmlFor="int-desc">Description</label>
                  <input
                    id="int-desc"
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    maxLength={1000}
                  />
                </div>
                {type === "outbound_webhook" ? (
                  <div className="inventory-field">
                    <label htmlFor="int-url">Destination URL</label>
                    <input
                      id="int-url"
                      value={url}
                      onChange={(e) => setUrl(e.target.value)}
                      placeholder="https://example.com/hooks/opspilot"
                    />
                  </div>
                ) : null}
              </div>
              {type === "outbound_webhook" ? (
                <fieldset>
                  <legend>Subscribed events</legend>
                  {SUPPORTED_EVENTS.map((ev) => (
                    <label key={ev}>
                      <input
                        type="checkbox"
                        checked={events.includes(ev)}
                        onChange={(e) =>
                          setEvents((prev) =>
                            e.target.checked ? [...prev, ev] : prev.filter((x) => x !== ev),
                          )
                        }
                      />{" "}
                      {ev}
                    </label>
                  ))}
                </fieldset>
              ) : null}
              <div className="inventory-form-actions">
                <button type="submit" className="primary-button" disabled={busy || !name.trim()}>
                  Create integration
                </button>
              </div>
            </form>
          ) : null}
          {state === "ready" && integrations.length === 0 ? (
            <EmptyState title="No integrations yet">
              Create an inbound or outbound webhook integration to connect external systems.
            </EmptyState>
          ) : null}
          {state === "ready" && integrations.length > 0 ? (
            <ul className="inventory-list">
              {integrations.map((i) => (
                <li key={i.id}>
                  <strong>{i.name}</strong> — {i.type} · {i.status}
                  <span>
                    {" "}
                    {i.description ? `${i.description} ` : ""}
                    Last success: {formatWhen(i.last_success_at)} · Last failure:{" "}
                    {formatWhen(i.last_failure_at)}
                    {i.last_error_code ? ` (${i.last_error_code})` : ""}
                  </span>
                  {canWriteIntegrations ? (
                    <span>
                      {" "}
                      {i.status === "enabled" ? (
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={busy}
                          onClick={() => void act(() => disableIntegration(organisationId, i.id, csrf), "Integration disabled.")}
                        >
                          Disable
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={busy}
                          onClick={() => void act(() => enableIntegration(organisationId, i.id, csrf), "Integration enabled.")}
                        >
                          Enable
                        </button>
                      )}{" "}
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={busy}
                        onClick={() => void handleRotate(i.id)}
                      >
                        Rotate secret
                      </button>
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      ) : null}

      {canReadIntegrations ? (
        <section className="inventory-panel" aria-labelledby="deliveries-title">
          <h2 id="deliveries-title">Deliveries</h2>
          {canWriteIntegrations ? (
            <button
              type="button"
              className="secondary-button"
              disabled={busy}
              onClick={() =>
                void act(async () => {
                  const s = await processOutboundDeliveries(organisationId, csrf);
                  setNotice(
                    `Processed outbound deliveries: attempted ${s.attempted}, delivered ${s.delivered}, failed ${s.failed}, dead ${s.dead}.`,
                  );
                }, "Outbound processing complete.")
              }
            >
              Process due outbound deliveries
            </button>
          ) : null}
          <h3>Outbound</h3>
          {state === "ready" && outbound.length === 0 ? (
            <p>No outbound deliveries yet.</p>
          ) : (
            <ul className="inventory-list">
              {outbound.map((d) => (
                <li key={d.id}>
                  <strong>{d.event_type}</strong> — {d.status} · attempts {d.attempts}/
                  {d.max_attempts}
                  {d.last_response_status ? ` · HTTP ${d.last_response_status}` : ""}
                  {d.last_error ? ` · ${d.last_error}` : ""} · next attempt{" "}
                  {formatWhen(d.next_attempt_at)}
                  {canWriteIntegrations && (d.status === "failed" || d.status === "dead") ? (
                    <>
                      {" "}
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={busy}
                        onClick={() => void act(() => retryOutboundDelivery(organisationId, d.id, csrf), "Delivery queued for retry.")}
                      >
                        Retry
                      </button>
                    </>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
          <h3>Inbound</h3>
          {state === "ready" && inbound.length === 0 ? (
            <p>No inbound deliveries yet.</p>
          ) : (
            <ul className="inventory-list">
              {inbound.map((d) => (
                <li key={d.id}>
                  <strong>{d.provider_event_id}</strong> — {d.status} · received{" "}
                  {formatWhen(d.received_at)}
                  {d.error_code ? ` · ${d.error_code}` : ""}
                  {d.incident_id ? ` · incident ${d.incident_id}` : ""}
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : null}

      {canReadAutomations ? (
        <section className="inventory-panel" aria-labelledby="automations-title">
          <h2 id="automations-title">Automation rules</h2>
          {canWriteAutomations ? (
            <form className="inventory-form" onSubmit={(e) => void handleCreateRule(e)}>
              <div className="inventory-form-heading">
                <h3>New rule</h3>
                <p>
                  Safe internal actions only: create an incident from an eligible event, or notify
                  owners/admins. Rules never execute arbitrary code or external actions.
                </p>
              </div>
              <div className="inventory-form-grid">
                <div className="inventory-field">
                  <label htmlFor="rule-name">Name</label>
                  <input
                    id="rule-name"
                    value={ruleName}
                    onChange={(e) => setRuleName(e.target.value)}
                    required
                    maxLength={120}
                  />
                </div>
                <div className="inventory-field">
                  <label htmlFor="rule-trigger">Trigger event</label>
                  <select id="rule-trigger" value={trigger} onChange={(e) => setTrigger(e.target.value)}>
                    {SUPPORTED_EVENTS.map((ev) => (
                      <option key={ev} value={ev}>
                        {ev}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="inventory-field">
                  <label htmlFor="rule-action">Action</label>
                  <select id="rule-action" value={action} onChange={(e) => setAction(e.target.value)}>
                    <option value="create_incident">Create incident</option>
                    <option value="notify_admins">Notify owners/admins</option>
                  </select>
                </div>
                <div className="inventory-field">
                  <label htmlFor="rule-desc">Description</label>
                  <input
                    id="rule-desc"
                    value={ruleDesc}
                    onChange={(e) => setRuleDesc(e.target.value)}
                    maxLength={1000}
                  />
                </div>
                <div className="inventory-field">
                  <label htmlFor="rule-service">Condition service ID (optional UUID)</label>
                  <input
                    id="rule-service"
                    value={condServiceId}
                    onChange={(e) => setCondServiceId(e.target.value)}
                    placeholder="Leave blank for all services"
                  />
                </div>
                {action === "create_incident" ? (
                  <>
                    <div className="inventory-field">
                      <label htmlFor="rule-severity">Incident severity (optional)</label>
                      <select
                        id="rule-severity"
                        value={actionSeverity}
                        onChange={(e) => setActionSeverity(e.target.value)}
                      >
                        <option value="">Derived from event</option>
                        {SEVERITIES.map((s) => (
                          <option key={s} value={s}>
                            {s}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="rule-prefix">Title prefix (optional)</label>
                      <input
                        id="rule-prefix"
                        value={titlePrefix}
                        onChange={(e) => setTitlePrefix(e.target.value)}
                        maxLength={80}
                      />
                    </div>
                  </>
                ) : null}
              </div>
              <fieldset>
                <legend>Condition severities (optional)</legend>
                {SEVERITIES.map((s) => (
                  <label key={s}>
                    <input
                      type="checkbox"
                      checked={condSeverities.includes(s)}
                      onChange={(e) =>
                        setCondSeverities((prev) =>
                          e.target.checked ? [...prev, s] : prev.filter((x) => x !== s),
                        )
                      }
                    />{" "}
                    {s}
                  </label>
                ))}
              </fieldset>
              <div className="inventory-form-actions">
                <button type="submit" className="primary-button" disabled={busy || !ruleName.trim()}>
                  Create rule
                </button>
              </div>
            </form>
          ) : null}
          {state === "ready" && rules.length === 0 ? (
            <EmptyState title="No automation rules yet">
              Create a rule to react to operational events with a safe internal action.
            </EmptyState>
          ) : null}
          {state === "ready" && rules.length > 0 ? (
            <ul className="inventory-list">
              {rules.map((r) => (
                <li key={r.id}>
                  <strong>{r.name}</strong> — {r.trigger_event_type} → {r.action_type} · {r.status}
                  {canWriteAutomations ? (
                    <>
                      {" "}
                      {r.status === "enabled" ? (
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={busy}
                          onClick={() => void act(() => disableAutomationRule(organisationId, r.id, csrf), "Rule disabled.")}
                        >
                          Disable
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={busy}
                          onClick={() => void act(() => enableAutomationRule(organisationId, r.id, csrf), "Rule enabled.")}
                        >
                          Enable
                        </button>
                      )}
                    </>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : null}
          <h3>Recent executions</h3>
          {state === "ready" && executions.length === 0 ? (
            <p>No rule executions yet.</p>
          ) : (
            <ul className="inventory-list">
              {executions.map((x) => (
                <li key={x.id}>
                  <strong>{x.trigger_event_type}</strong> — {x.status} · {formatWhen(x.executed_at)}
                  {x.error_code ? ` · ${x.error_code}` : ""}
                  {x.detail ? ` · ${x.detail}` : ""}
                  {x.incident_id ? ` · incident ${x.incident_id}` : ""}
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : null}
    </main>
  );
}
