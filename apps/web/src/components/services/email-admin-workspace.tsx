"use client";

/* eslint-disable @next/next/no-html-link-for-pages -- OIDC start is a server-side redirect route, not a Next.js page */

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import {
  ApiError,
  errorMessage,
  fetchSession,
  type InventoryAccess,
} from "@/lib/inventory";
import {
  createEmailProvider,
  createScheduledReport,
  deleteScheduledReport,
  disableEmailProvider,
  enableEmailProvider,
  fetchEmailAccess,
  fetchEmailOperations,
  listEmailOutbox,
  listEmailProviders,
  listEmailRoutingPolicies,
  listScheduledReportExecutions,
  listScheduledReports,
  processDueEmail,
  providerVerificationErrorMessage,
  retryEmailOutbox,
  runScheduledReportNow,
  testSendEmailProvider,
  updateEmailProvider,
  updateScheduledReport,
  upsertEmailRoutingPolicy,
  verifyEmailProvider,
  type EmailOutboxItem,
  type EmailOutboxStatus,
  type EmailProvider,
  type EmailProviderType,
  type EmailRoutingPolicy,
  type FallbackPolicy,
  type OperationsOverview,
  type ReportType,
  type ScheduledReport,
  type ScheduledReportExecution,
} from "@/lib/email-admin";
import { EmptyState, ErrorState, LoadingState } from "@/components/inventory/inventory-ui";

type PageState =
  | { kind: "loading" }
  | { kind: "signedOut" }
  | { kind: "denied" }
  | { kind: "notFound" }
  | { kind: "unavailable"; message: string }
  | { kind: "ready"; access: InventoryAccess; csrf: string };

type Tab = "providers" | "routing" | "history" | "operations" | "schedules";

const ORGANISATION_ID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const PROVIDER_TYPES: EmailProviderType[] = ["smtp", "sendgrid", "mailgun", "ses", "brevo", "resend"];
const PROVIDER_TYPE_LABELS: Record<EmailProviderType, string> = {
  smtp: "SMTP",
  sendgrid: "SendGrid",
  mailgun: "Mailgun",
  ses: "Amazon SES",
  brevo: "Brevo",
  resend: "Resend",
};
const REPORT_TYPES: ReportType[] = ["incident_summary", "service_health", "operational_summary"];
const OUTBOX_STATUSES: EmailOutboxStatus[] = ["pending", "processing", "delivered", "failed", "dead"];
const CATEGORIES = [
  "account_verification",
  "invitation",
  "password_reset",
  "login_security",
  "incident_created",
  "incident_escalation",
  "incident_assigned",
  "incident_status_change",
  "service_health_alert",
  "scheduled_report",
  "admin_notification",
];
const FALLBACK_POLICIES: FallbackPolicy[] = ["platform_if_available", "fail", "queue"];

function formatWhen(value: string | null): string {
  if (!value) return "never";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

function providerLabel(provider: EmailProvider): string {
  return `${provider.name} (${provider.type})`;
}

function parseJsonObject(value: string, label: string): Record<string, unknown> {
  if (!value.trim()) return {};
  let parsed: unknown;
  try {
    parsed = JSON.parse(value);
  } catch {
    throw new Error(`${label} must be valid JSON.`);
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error(`${label} must be a JSON object.`);
  }
  return parsed as Record<string, unknown>;
}

function splitRecipients(value: string): string[] {
  return value
    .split(/[,\n]/)
    .map((entry) => entry.trim())
    .filter(Boolean);
}

export function EmailAdminWorkspace({ organisationId }: { organisationId: string }) {
  const [page, setPage] = useState<PageState>({ kind: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [tab, setTab] = useState<Tab>("providers");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [providers, setProviders] = useState<EmailProvider[]>([]);
  const [routing, setRouting] = useState<EmailRoutingPolicy[]>([]);
  const [outbox, setOutbox] = useState<EmailOutboxItem[]>([]);
  const [outboxTotal, setOutboxTotal] = useState(0);
  const [operations, setOperations] = useState<OperationsOverview | null>(null);
  const [reports, setReports] = useState<ScheduledReport[]>([]);
  const [executions, setExecutions] = useState<ScheduledReportExecution[]>([]);
  const [loaded, setLoaded] = useState(false);

  const [providerName, setProviderName] = useState("");
  const [providerType, setProviderType] = useState<EmailProviderType>("smtp");
  const [providerSender, setProviderSender] = useState("");
  const [providerSenderName, setProviderSenderName] = useState("");
  const [providerPriority, setProviderPriority] = useState("100");
  const [providerConfig, setProviderConfig] = useState('{"host":"smtp.example.com","port":587}');
  const [providerCredentials, setProviderCredentials] = useState("");
  const [testRecipient, setTestRecipient] = useState<Record<string, string>>({});
  const [credentialDraft, setCredentialDraft] = useState<Record<string, string>>({});

  const [routingCategory, setRoutingCategory] = useState(CATEGORIES[0]);
  const [routingPrimary, setRoutingPrimary] = useState("");
  const [routingFallback, setRoutingFallback] = useState("");
  const [routingPolicy, setRoutingPolicy] = useState<FallbackPolicy>("platform_if_available");
  const [routingEnabled, setRoutingEnabled] = useState(true);

  const [historyStatus, setHistoryStatus] = useState("");
  const [historyCategory, setHistoryCategory] = useState("");
  const [historyProvider, setHistoryProvider] = useState("");
  const [historyRecipient, setHistoryRecipient] = useState("");
  const [historyFrom, setHistoryFrom] = useState("");
  const [historyTo, setHistoryTo] = useState("");

  const [reportName, setReportName] = useState("");
  const [reportDescription, setReportDescription] = useState("");
  const [reportType, setReportType] = useState<ReportType>("operational_summary");
  const [reportCron, setReportCron] = useState("0 8 * * *");
  const [reportTimezone, setReportTimezone] = useState("UTC");
  const [reportRecipients, setReportRecipients] = useState("");
  const [reportEnabled, setReportEnabled] = useState(true);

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
          const access = await fetchEmailAccess(organisationId, controller.signal);
          if (controller.signal.aborted) return;
          if (!access.permissions.includes("email.read")) {
            setPage({ kind: "denied" });
            return;
          }
          setPage({ kind: "ready", access, csrf: session.csrf_token });
        } catch (err) {
          if (controller.signal.aborted) return;
          if (err instanceof ApiError && err.status === 401) {
            setPage({ kind: "signedOut" });
            return;
          }
          if (err instanceof ApiError && err.status === 403) {
            setPage({ kind: "denied" });
            return;
          }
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

  const permissions = page.kind === "ready" ? page.access.permissions : [];
  const canManage = permissions.includes("email.manage");
  const canHistory = permissions.includes("email.history.read");
  const canRetry = permissions.includes("email.retry");
  const canWorker = permissions.includes("worker.read");
  const canScheduledRead = permissions.includes("scheduled_reports.read");
  const canScheduledManage = permissions.includes("scheduled_reports.manage");

  const loadOutbox = useCallback(async () => {
    if (!canHistory) return;
    const filters: Parameters<typeof listEmailOutbox>[1] = { limit: 100 };
    if (OUTBOX_STATUSES.includes(historyStatus as EmailOutboxStatus)) {
      filters.status = historyStatus as EmailOutboxStatus;
    }
    if (historyCategory) filters.category = historyCategory;
    if (historyProvider) filters.provider_id = historyProvider;
    if (historyRecipient.trim()) filters.recipient = historyRecipient.trim();
    if (historyFrom) filters.from = new Date(`${historyFrom}T00:00:00`).toISOString();
    if (historyTo) filters.to = new Date(`${historyTo}T23:59:59.999`).toISOString();
    const response = await listEmailOutbox(organisationId, filters);
    setOutbox(response.items);
    setOutboxTotal(response.total);
  }, [
    canHistory,
    historyStatus,
    historyCategory,
    historyProvider,
    historyRecipient,
    historyFrom,
    historyTo,
    organisationId,
  ]);

  const loadAll = useCallback(
    async (signal?: AbortSignal) => {
      setLoadError(null);
      try {
        await Promise.all([
          listEmailProviders(organisationId, signal).then(setProviders),
          listEmailRoutingPolicies(organisationId, signal).then((r) => setRouting(r.items)),
          canHistory
            ? listEmailOutbox(organisationId, { limit: 100 }, signal).then((r) => {
                setOutbox(r.items);
                setOutboxTotal(r.total);
              })
            : Promise.resolve(),
          canWorker
            ? fetchEmailOperations(organisationId, signal).then(setOperations)
            : Promise.resolve(),
          canScheduledRead
            ? Promise.all([
                listScheduledReports(organisationId, signal),
                listScheduledReportExecutions(organisationId, { limit: 50 }, signal),
              ]).then(([r, e]) => {
                setReports(r.items);
                setExecutions(e.items);
              })
            : Promise.resolve(),
        ]);
        setLoaded(true);
      } catch (err) {
        if (signal?.aborted) return;
        setLoadError(errorMessage(err));
      }
    },
    [organisationId, canHistory, canWorker, canScheduledRead],
  );

  useEffect(() => {
    if (page.kind !== "ready") return;
    const controller = new AbortController();
    setLoaded(false);
    void loadAll(controller.signal);
    return () => controller.abort();
  }, [page.kind, loadAll]);

  async function act(work: () => Promise<void>, successMessage?: string) {
    setBusy(true);
    setNotice(null);
    try {
      await work();
      if (successMessage) setNotice(successMessage);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        setReloadToken((value) => value + 1);
        return;
      }
      setNotice(err instanceof Error && !(err instanceof ApiError) ? err.message : errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (page.kind === "loading") {
    return (
      <main className="inventory-page">
        <LoadingState label="Loading email administration..." />
      </main>
    );
  }
  if (page.kind === "signedOut") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Sign in to manage email</h1>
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
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Access denied</h1>
          <p>You do not have permission to manage email for this organisation.</p>
          <Link className="inventory-text-link" href="/">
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
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Organisation not found</h1>
          <p>The organisation in this address is not valid.</p>
          <Link className="inventory-text-link" href="/">
            Back to organizations
          </Link>
        </section>
      </main>
    );
  }
  if (page.kind === "unavailable") {
    return (
      <main className="inventory-page">
        <section className="inventory-gate">
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Email administration unavailable</h1>
          <p>{page.message}</p>
          <button
            type="button"
            className="secondary-button"
            onClick={() => setReloadToken((value) => value + 1)}
          >
            Try again
          </button>
        </section>
      </main>
    );
  }

  const { csrf } = page;
  const tabs: Array<{ id: Tab; label: string; visible: boolean }> = [
    { id: "providers", label: "Providers", visible: true },
    { id: "routing", label: "Routing", visible: true },
    { id: "history", label: "Delivery history", visible: canHistory },
    { id: "operations", label: "Queue & worker", visible: canWorker },
    { id: "schedules", label: "Scheduled reports", visible: canScheduledRead },
  ];

  async function handleCreateProvider(event: FormEvent) {
    event.preventDefault();
    await act(async () => {
      const config = parseJsonObject(providerConfig, "Configuration");
      const credentials = parseJsonObject(providerCredentials, "Credentials");
      const priority = Number(providerPriority);
      if (!Number.isInteger(priority) || priority < 0 || priority > 1000) {
        throw new Error("Priority must be an integer between 0 and 1000.");
      }
      await createEmailProvider(
        organisationId,
        {
          name: providerName.trim(),
          type: providerType,
          config,
          credentials,
          sender_name: providerSenderName.trim() || null,
          sender_address: providerSender.trim(),
          priority,
        },
        csrf,
      );
      setProviderName("");
      setProviderSender("");
      setProviderSenderName("");
      setProviderPriority("100");
      setProviderConfig('{"host":"smtp.example.com","port":587}');
      setProviderCredentials("");
      await loadAll();
    }, "Email provider created.");
  }

  async function handleUpdatePriority(provider: EmailProvider, value: string) {
    const priority = Number(value);
    if (!Number.isInteger(priority) || priority < 0 || priority > 1000) {
      setNotice("Priority must be an integer between 0 and 1000.");
      return;
    }
    await act(async () => {
      await updateEmailProvider(organisationId, provider.id, { priority }, csrf);
      await loadAll();
    }, "Provider priority updated.");
  }

  async function handleVerify(provider: EmailProvider) {
    await act(async () => {
      const result = await verifyEmailProvider(organisationId, provider.id, csrf);
      await loadAll();
      setNotice(
        result.verification_ok
          ? `${provider.name} verified successfully.`
          : providerVerificationErrorMessage(result.error_code) ?? "Provider verification failed. Check the configuration and try again.",
      );
    });
  }

  async function handleTestSend(provider: EmailProvider) {
    const recipient = (testRecipient[provider.id] ?? "").trim();
    if (!recipient) {
      setNotice("Enter a recipient email address for the test send.");
      return;
    }
    await act(async () => {
      const result = await testSendEmailProvider(organisationId, provider.id, recipient, csrf);
      await loadAll();
      setNotice(
        result.delivered
          ? `Test email sent via ${provider.name}.`
          : `Test send failed${result.error_code ? `: ${result.error_code}` : "."}`,
      );
    });
  }

  async function handleRoutingSave(event: FormEvent) {
    event.preventDefault();
    await act(async () => {
      await upsertEmailRoutingPolicy(
        organisationId,
        routingCategory,
        {
          primary_provider_id: routingPrimary || null,
          fallback_provider_id: routingFallback || null,
          fallback_policy: routingPolicy,
          enabled: routingEnabled,
        },
        csrf,
      );
      await loadAll();
    }, "Routing policy saved.");
  }

  async function handleHistoryApply(event: FormEvent) {
    event.preventDefault();
    await act(async () => {
      await loadOutbox();
    });
  }

  async function handleCreateReport(event: FormEvent) {
    event.preventDefault();
    await act(async () => {
      await createScheduledReport(
        organisationId,
        {
          name: reportName.trim(),
          description: reportDescription.trim() || null,
          report_type: reportType,
          report_config: {},
          schedule_cron: reportCron.trim(),
          schedule_timezone: reportTimezone.trim(),
          email_recipients: splitRecipients(reportRecipients),
          enabled: reportEnabled,
        },
        csrf,
      );
      setReportName("");
      setReportDescription("");
      setReportRecipients("");
      await loadAll();
    }, "Scheduled report created.");
  }

  return (
    <main className="inventory-page">
      <Link className="inventory-back-link" href={`/organisations/${organisationId}/overview`}>
        Operations overview
      </Link>
      <header className="inventory-header">
        <div>
          <p className="eyebrow">UTS OPSPILOT</p>
          <h1>Email administration</h1>
          <p className="inventory-subtitle">
            {page.access.name} · providers, routing, delivery history, worker health and scheduled reports.
          </p>
        </div>
        <nav className="organisation-nav" aria-label="Organisation sections">
          <Link className="secondary-button" href={`/organisations/${organisationId}/inventory`}>
            Inventory
          </Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/services`}>
            Services
          </Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/incidents`}>
            Incidents
          </Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/reports`}>
            Reports
          </Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/integrations`}>
            Integrations
          </Link>
          <Link className="secondary-button" href={`/organisations/${organisationId}/onboarding`}>
            Onboarding
          </Link>
        </nav>
      </header>

      <div className="inventory-tabs" role="tablist" aria-label="Email administration sections">
        {tabs
          .filter((entry) => entry.visible)
          .map((entry) => (
            <button
              key={entry.id}
              type="button"
              role="tab"
              id={`email-tab-${entry.id}`}
              aria-selected={tab === entry.id}
              aria-controls={`email-panel-${entry.id}`}
              tabIndex={tab === entry.id ? 0 : -1}
              onClick={() => setTab(entry.id)}
            >
              {entry.label}
            </button>
          ))}
      </div>

      <div className="inventory-announcement" role="status" aria-live="polite">
        {notice}
      </div>
      {loadError ? <ErrorState message={loadError} onRetry={() => void loadAll()} /> : null}
      {!loaded && !loadError ? <LoadingState label="Loading email administration..." /> : null}

      {loaded ? (
        <>
          <div
            role="tabpanel"
            id="email-panel-providers"
            aria-labelledby="email-tab-providers"
            hidden={tab !== "providers"}
          >
            <section className="inventory-panel" aria-labelledby="email-providers-title">
              <h2 id="email-providers-title">Providers</h2>
              {canManage ? (
                <form className="inventory-form" onSubmit={(e) => void handleCreateProvider(e)}>
                  <div className="inventory-form-heading">
                    <h3>Add email provider</h3>
                    <p>
                      Credentials are write-only and encrypted at rest. Lower priority values are preferred when
                      selecting a verified default provider.
                    </p>
                  </div>
                  <div className="inventory-form-grid">
                    <div className="inventory-field">
                      <label htmlFor="email-provider-name">Name</label>
                      <input
                        id="email-provider-name"
                        value={providerName}
                        onChange={(e) => setProviderName(e.target.value)}
                        required
                        maxLength={120}
                      />
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="email-provider-type">Type</label>
                      <select
                        id="email-provider-type"
                        value={providerType}
                        onChange={(e) => setProviderType(e.target.value as EmailProviderType)}
                      >
                        {PROVIDER_TYPES.map((type) => (
                          <option key={type} value={type}>
                            {PROVIDER_TYPE_LABELS[type]}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="email-provider-sender">Sender address</label>
                      <input
                        id="email-provider-sender"
                        type="email"
                        value={providerSender}
                        onChange={(e) => setProviderSender(e.target.value)}
                        required
                      />
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="email-provider-sender-name">Sender name (optional)</label>
                      <input
                        id="email-provider-sender-name"
                        value={providerSenderName}
                        onChange={(e) => setProviderSenderName(e.target.value)}
                        maxLength={120}
                      />
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="email-provider-priority">Priority (0-1000)</label>
                      <input
                        id="email-provider-priority"
                        type="number"
                        min={0}
                        max={1000}
                        value={providerPriority}
                        onChange={(e) => setProviderPriority(e.target.value)}
                        required
                      />
                    </div>
                  </div>
                  <div className="inventory-form-grid">
                    <div className="inventory-field">
                      <label htmlFor="email-provider-config">Configuration JSON</label>
                      <textarea
                        id="email-provider-config"
                        rows={3}
                        value={providerConfig}
                        onChange={(e) => setProviderConfig(e.target.value)}
                      />
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="email-provider-credentials">Credentials JSON (write-only)</label>
                      <textarea
                        id="email-provider-credentials"
                        rows={3}
                        value={providerCredentials}
                        onChange={(e) => setProviderCredentials(e.target.value)}
                        placeholder={
                          providerType === "brevo" || providerType === "resend"
                            ? '{"api_key":"..."}'
                            : '{"username":"ops","password":"..."}'
                        }
                      />
                      {providerType === "brevo" || providerType === "resend" ? (
                        <p>Use the provider API key as <code>api_key</code>. OpsPilot checks the exact sender domain during verification; publish the provider DNS records and verify the sender first.</p>
                      ) : null}
                    </div>
                  </div>
                  <div className="inventory-form-actions">
                    <button type="submit" className="primary-button" disabled={busy}>
                      Add provider
                    </button>
                  </div>
                </form>
              ) : (
                <p>Read-only access. Ask an administrator to change email providers.</p>
              )}
              {providers.length === 0 ? (
                <EmptyState title="No email providers yet">
                  Add a provider so OpsPilot can send verification, security and operational emails.
                </EmptyState>
              ) : (
                <ul className="inventory-list">
                  {providers.map((provider) => (
                    <li key={provider.id} className="inventory-record">
                      <div>
                        <strong>{provider.name}</strong>{" "}
                        <span className={`inventory-badge inventory-badge-${provider.health === "healthy" ? "active" : provider.health === "disabled" ? "archived" : "maintenance"}`}>
                          {provider.health}
                        </span>{" "}
                        · {provider.type} · priority {provider.priority}
                        <div>
                          From {provider.sender_address}
                          {provider.sender_name ? ` (${provider.sender_name})` : ""} · credentials{" "}
                          {provider.has_credentials ? "configured" : "missing"}
                          {provider.credentials_hint ? ` (${provider.credentials_hint})` : ""}
                        </div>
                        <div>
                          Verified: {formatWhen(provider.verified_at)} · Last used: {formatWhen(provider.last_used_at)}
                          {provider.verification_error
                            ? ` | Error: ${providerVerificationErrorMessage(provider.verification_error) ?? provider.verification_error}`
                            : ""}
                        </div>
                      </div>
                      {canManage ? (
                        <div className="inventory-record-actions">
                          <button
                            type="button"
                            className="secondary-button"
                            disabled={busy}
                            onClick={() => void handleVerify(provider)}
                          >
                            Verify
                          </button>
                          <input
                            aria-label={`New credentials JSON for ${provider.name}`}
                            placeholder="New credentials JSON"
                            value={credentialDraft[provider.id] ?? ""}
                            onChange={(e) =>
                              setCredentialDraft((prev) => ({ ...prev, [provider.id]: e.target.value }))
                            }
                          />
                          <button
                            type="button"
                            className="secondary-button"
                            disabled={busy || !(credentialDraft[provider.id] ?? "").trim()}
                            onClick={() =>
                              void act(async () => {
                                const credentials = parseJsonObject(
                                  credentialDraft[provider.id] ?? "",
                                  "Credentials",
                                );
                                await updateEmailProvider(
                                  organisationId,
                                  provider.id,
                                  { credentials },
                                  csrf,
                                );
                                setCredentialDraft((prev) => ({ ...prev, [provider.id]: "" }));
                                await loadAll();
                              }, "Provider credentials updated.")
                            }
                          >
                            Update credentials
                          </button>
                          {provider.status === "disabled" ? (
                            <button
                              type="button"
                              className="secondary-button"
                              disabled={busy}
                              onClick={() =>
                                void act(async () => {
                                  await enableEmailProvider(organisationId, provider.id, csrf);
                                  await loadAll();
                                }, "Provider enabled.")
                              }
                            >
                              Enable
                            </button>
                          ) : (
                            <button
                              type="button"
                              className="secondary-button"
                              disabled={busy}
                              onClick={() =>
                                void act(async () => {
                                  await disableEmailProvider(organisationId, provider.id, csrf);
                                  await loadAll();
                                }, "Provider disabled.")
                              }
                            >
                              Disable
                            </button>
                          )}
                          <label>
                            Priority{" "}
                            <input
                              type="number"
                              min={0}
                              max={1000}
                              defaultValue={provider.priority}
                              aria-label={`Priority for ${provider.name}`}
                              onBlur={(e) => {
                                if (Number(e.target.value) !== provider.priority) {
                                  void handleUpdatePriority(provider, e.target.value);
                                }
                              }}
                            />
                          </label>
                          <label>
                            Test recipient{" "}
                            <input
                              type="email"
                              value={testRecipient[provider.id] ?? ""}
                              placeholder="you@example.com"
                              onChange={(e) =>
                                setTestRecipient((prev) => ({ ...prev, [provider.id]: e.target.value }))
                              }
                            />
                          </label>
                          <button
                            type="button"
                            className="secondary-button"
                            disabled={busy}
                            onClick={() => void handleTestSend(provider)}
                          >
                            Send test
                          </button>
                        </div>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          <div
            role="tabpanel"
            id="email-panel-routing"
            aria-labelledby="email-tab-routing"
            hidden={tab !== "routing"}
          >
            <section className="inventory-panel" aria-labelledby="email-routing-title">
              <h2 id="email-routing-title">Routing policies</h2>
              {canManage ? (
                <form className="inventory-form" onSubmit={(e) => void handleRoutingSave(e)}>
                  <div className="inventory-form-heading">
                    <h3>Configure category routing</h3>
                    <p>Choose which provider handles each email category and what happens if it is unavailable.</p>
                  </div>
                  <div className="inventory-form-grid">
                    <div className="inventory-field">
                      <label htmlFor="routing-category">Category</label>
                      <select
                        id="routing-category"
                        value={routingCategory}
                        onChange={(e) => setRoutingCategory(e.target.value)}
                      >
                        {CATEGORIES.map((category) => (
                          <option key={category} value={category}>
                            {category}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="routing-primary">Primary provider</label>
                      <select
                        id="routing-primary"
                        value={routingPrimary}
                        onChange={(e) => setRoutingPrimary(e.target.value)}
                      >
                        <option value="">None / platform default</option>
                        {providers.map((provider) => (
                          <option key={provider.id} value={provider.id}>
                            {providerLabel(provider)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="routing-fallback">Fallback provider</label>
                      <select
                        id="routing-fallback"
                        value={routingFallback}
                        onChange={(e) => setRoutingFallback(e.target.value)}
                      >
                        <option value="">None</option>
                        {providers.map((provider) => (
                          <option key={provider.id} value={provider.id}>
                            {providerLabel(provider)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="routing-policy">Fallback policy</label>
                      <select
                        id="routing-policy"
                        value={routingPolicy}
                        onChange={(e) => setRoutingPolicy(e.target.value as FallbackPolicy)}
                      >
                        {FALLBACK_POLICIES.map((policy) => (
                          <option key={policy} value={policy}>
                            {policy}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <label>
                    <input
                      type="checkbox"
                      checked={routingEnabled}
                      onChange={(e) => setRoutingEnabled(e.target.checked)}
                    />{" "}
                    Enabled
                  </label>
                  <div className="inventory-form-actions">
                    <button type="submit" className="primary-button" disabled={busy}>
                      Save routing policy
                    </button>
                  </div>
                </form>
              ) : null}
              {routing.length === 0 ? (
                <EmptyState title="No routing overrides">All categories use the default provider selection.</EmptyState>
              ) : (
                <ul className="inventory-list">
                  {routing.map((policy) => (
                    <li key={policy.id} className="inventory-record">
                      <div>
                        <strong>{policy.category}</strong> · fallback: {policy.fallback_policy} ·{" "}
                        {policy.enabled ? "enabled" : "disabled"}
                        <div>
                          Primary:{" "}
                          {policy.primary_provider_id
                            ? providers.find((p) => p.id === policy.primary_provider_id)?.name ??
                              policy.primary_provider_id
                            : "platform default"}{" "}
                          · Fallback:{" "}
                          {policy.fallback_provider_id
                            ? providers.find((p) => p.id === policy.fallback_provider_id)?.name ??
                              policy.fallback_provider_id
                            : "none"}
                        </div>
                      </div>
                      {canManage ? (
                        <div className="inventory-record-actions">
                          <button
                            type="button"
                            className="secondary-button"
                            onClick={() => {
                              setRoutingCategory(policy.category);
                              setRoutingPrimary(policy.primary_provider_id ?? "");
                              setRoutingFallback(policy.fallback_provider_id ?? "");
                              setRoutingPolicy(policy.fallback_policy);
                              setRoutingEnabled(policy.enabled);
                            }}
                          >
                            Edit
                          </button>
                        </div>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          <div
            role="tabpanel"
            id="email-panel-history"
            aria-labelledby="email-tab-history"
            hidden={tab !== "history"}
          >
            <section className="inventory-panel" aria-labelledby="email-history-title">
              <h2 id="email-history-title">Delivery history</h2>
              {canManage ? (
                <button
                  type="button"
                  className="secondary-button"
                  disabled={busy}
                  onClick={() =>
                    void act(async () => {
                      const result = await processDueEmail(organisationId, csrf);
                      await loadAll();
                      setNotice(
                        `Processed email queue: attempted ${result.attempted}, delivered ${result.delivered}, failed ${result.failed}, dead ${result.dead}.`,
                      );
                    })
                  }
                >
                  Process due emails now
                </button>
              ) : null}
              <form className="inventory-form" onSubmit={(e) => void handleHistoryApply(e)}>
                <div className="inventory-form-grid">
                  <div className="inventory-field">
                    <label htmlFor="history-status">Status</label>
                    <select
                      id="history-status"
                      value={historyStatus}
                      onChange={(e) => setHistoryStatus(e.target.value)}
                    >
                      <option value="">All statuses</option>
                      {OUTBOX_STATUSES.map((status) => (
                        <option key={status} value={status}>
                          {status}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="inventory-field">
                    <label htmlFor="history-category">Category</label>
                    <select
                      id="history-category"
                      value={historyCategory}
                      onChange={(e) => setHistoryCategory(e.target.value)}
                    >
                      <option value="">All categories</option>
                      {CATEGORIES.map((category) => (
                        <option key={category} value={category}>
                          {category}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="inventory-field">
                    <label htmlFor="history-provider">Provider</label>
                    <select
                      id="history-provider"
                      value={historyProvider}
                      onChange={(e) => setHistoryProvider(e.target.value)}
                    >
                      <option value="">All providers</option>
                      {providers.map((provider) => (
                        <option key={provider.id} value={provider.id}>
                          {providerLabel(provider)}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="inventory-field">
                    <label htmlFor="history-recipient">Recipient contains</label>
                    <input
                      id="history-recipient"
                      value={historyRecipient}
                      onChange={(e) => setHistoryRecipient(e.target.value)}
                      maxLength={200}
                    />
                  </div>
                  <div className="inventory-field">
                    <label htmlFor="history-from">From date</label>
                    <input
                      id="history-from"
                      type="date"
                      value={historyFrom}
                      onChange={(e) => setHistoryFrom(e.target.value)}
                    />
                  </div>
                  <div className="inventory-field">
                    <label htmlFor="history-to">To date</label>
                    <input
                      id="history-to"
                      type="date"
                      value={historyTo}
                      onChange={(e) => setHistoryTo(e.target.value)}
                    />
                  </div>
                </div>
                <div className="inventory-form-actions">
                  <button type="submit" className="primary-button" disabled={busy}>
                    Apply filters
                  </button>
                </div>
              </form>
              {outbox.length === 0 ? (
                <EmptyState title="No matching emails">No outbox messages match these filters.</EmptyState>
              ) : (
                <>
                  <p>
                    Showing {outbox.length} of {outboxTotal} messages.
                  </p>
                  <ul className="inventory-list">
                    {outbox.map((item) => (
                      <li key={item.id} className="inventory-record">
                        <div>
                          <strong>{item.subject}</strong> · {item.status} · {item.category} · attempts{" "}
                          {item.attempts}/{item.max_attempts}
                          <div>
                            To {item.recipient_email} · {item.provider_type ?? "unrouted"} · created{" "}
                            {formatWhen(item.created_at)} · last attempt {formatWhen(item.last_attempt_at)}
                          </div>
                          <div>
                            {item.last_error ? `Error: ${item.last_error}` : "No error"}
                            {item.last_response_status ? ` · HTTP ${item.last_response_status}` : ""}
                            {item.fallback_used ? ` · fallback used (${item.fallback_reason ?? "unknown"})` : ""}
                          </div>
                        </div>
                        {canRetry && (item.status === "failed" || item.status === "dead") ? (
                          <div className="inventory-record-actions">
                            <button
                              type="button"
                              className="secondary-button"
                              disabled={busy}
                              onClick={() =>
                                void act(async () => {
                                  await retryEmailOutbox(organisationId, item.id, csrf);
                                  await loadOutbox();
                                }, "Message queued for retry.")
                              }
                            >
                              Retry
                            </button>
                          </div>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </section>
          </div>

          <div
            role="tabpanel"
            id="email-panel-operations"
            aria-labelledby="email-tab-operations"
            hidden={tab !== "operations"}
          >
            <section className="inventory-panel" aria-labelledby="email-operations-title">
              <h2 id="email-operations-title">Queue &amp; worker health</h2>
              <button
                type="button"
                className="secondary-button"
                disabled={busy}
                onClick={() => void act(async () => loadAll(), "Operations refreshed.")}
              >
                Refresh
              </button>
              {!operations ? (
                <LoadingState label="Loading operations overview..." />
              ) : (
                <>
                  <p>
                    Server time: {formatWhen(operations.server_time)} · queue due now: {operations.outbox_due} · oldest
                    pending: {formatWhen(operations.outbox_oldest_pending_at)}
                  </p>
                  <h3>Email queue</h3>
                  <ul>
                    {Object.entries(operations.outbox_counts).map(([status, count]) => (
                      <li key={status}>
                        {status}: {count}
                      </li>
                    ))}
                    <li>Delivered in last 24h: {operations.delivered_24h}</li>
                    <li>Failed or dead in last 24h: {operations.failed_24h}</li>
                  </ul>
                  <h3>Providers</h3>
                  <ul>
                    {Object.entries(operations.provider_counts).map(([status, count]) => (
                      <li key={status}>
                        {status}: {count}
                      </li>
                    ))}
                  </ul>
                  <h3>Worker jobs</h3>
                  <ul>
                    {Object.entries(operations.worker_jobs_counts).map(([status, count]) => (
                      <li key={status}>
                        {status}: {count}
                      </li>
                    ))}
                    {Object.entries(operations.worker_jobs_by_type).map(([type, count]) => (
                      <li key={type}>
                        type {type}: {count}
                      </li>
                    ))}
                  </ul>
                  <h3>Scheduled reports</h3>
                  <p>
                    Enabled: {operations.scheduled_enabled} · due now: {operations.scheduled_due}
                    {Object.entries(operations.scheduled_by_last_status).map(([status, count]) => (
                      <span key={status}>
                        {" "}
                        · last {status}: {count}
                      </span>
                    ))}
                  </p>
                  <h3>Worker heartbeats</h3>
                  {operations.workers.length === 0 ? (
                    <EmptyState title="No worker heartbeats">
                      The background worker has not reported for this organisation yet.
                    </EmptyState>
                  ) : (
                    <ul className="inventory-list">
                      {operations.workers.map((worker) => (
                        <li key={worker.worker_id} className="inventory-record">
                          <div>
                            <strong>{worker.worker_id}</strong> · {worker.status} · polls {worker.polls} · claimed{" "}
                            {worker.claimed} · delivered {worker.delivered} · failed {worker.failed} · dead {worker.dead}
                            <div>
                              Started {formatWhen(worker.started_at)} · last poll {formatWhen(worker.last_poll_at)} ·
                              last success {formatWhen(worker.last_success_at)}
                            </div>
                            <div>
                              lost lease {worker.lost_lease} · released {worker.released} · tenant failures{" "}
                              {worker.tenant_failures} · discovery failures {worker.discovery_failures}
                              {worker.last_error_type ? ` · last error ${worker.last_error_type}` : ""}
                            </div>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </>
              )}
            </section>
          </div>

          <div
            role="tabpanel"
            id="email-panel-schedules"
            aria-labelledby="email-tab-schedules"
            hidden={tab !== "schedules"}
          >
            <section className="inventory-panel" aria-labelledby="scheduled-reports-title">
              <h2 id="scheduled-reports-title">Scheduled reports</h2>
              {canScheduledManage ? (
                <form className="inventory-form" onSubmit={(e) => void handleCreateReport(e)}>
                  <div className="inventory-form-heading">
                    <h3>Create schedule</h3>
                    <p>Reports are generated by the background worker and emailed to the configured recipients.</p>
                  </div>
                  <div className="inventory-form-grid">
                    <div className="inventory-field">
                      <label htmlFor="report-name">Name</label>
                      <input
                        id="report-name"
                        value={reportName}
                        onChange={(e) => setReportName(e.target.value)}
                        required
                        maxLength={120}
                      />
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="report-type">Report type</label>
                      <select
                        id="report-type"
                        value={reportType}
                        onChange={(e) => setReportType(e.target.value as ReportType)}
                      >
                        {REPORT_TYPES.map((type) => (
                          <option key={type} value={type}>
                            {type}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="report-cron">Schedule (cron)</label>
                      <input
                        id="report-cron"
                        value={reportCron}
                        onChange={(e) => setReportCron(e.target.value)}
                        required
                      />
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="report-timezone">Timezone</label>
                      <input
                        id="report-timezone"
                        value={reportTimezone}
                        onChange={(e) => setReportTimezone(e.target.value)}
                        required
                      />
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="report-description">Description</label>
                      <input
                        id="report-description"
                        value={reportDescription}
                        onChange={(e) => setReportDescription(e.target.value)}
                        maxLength={500}
                      />
                    </div>
                    <div className="inventory-field">
                      <label htmlFor="report-recipients">Recipients (comma separated)</label>
                      <input
                        id="report-recipients"
                        value={reportRecipients}
                        onChange={(e) => setReportRecipients(e.target.value)}
                        required
                        placeholder="ops@example.com, oncall@example.com"
                      />
                    </div>
                  </div>
                  <label>
                    <input
                      type="checkbox"
                      checked={reportEnabled}
                      onChange={(e) => setReportEnabled(e.target.checked)}
                    />{" "}
                    Enabled
                  </label>
                  <div className="inventory-form-actions">
                    <button type="submit" className="primary-button" disabled={busy}>
                      Create schedule
                    </button>
                  </div>
                </form>
              ) : (
                <p>Read-only access. Ask an administrator to change scheduled reports.</p>
              )}
              {reports.length === 0 ? (
                <EmptyState title="No scheduled reports">Create a schedule to deliver recurring operational summaries.</EmptyState>
              ) : (
                <ul className="inventory-list">
                  {reports.map((report) => (
                    <li key={report.id} className="inventory-record">
                      <div>
                        <strong>{report.name}</strong> · {report.report_type} ·{" "}
                        {report.enabled ? "enabled" : "disabled"} · cron {report.schedule_cron} ({report.schedule_timezone})
                        <div>
                          Recipients: {report.email_recipients.join(", ")} · next run {formatWhen(report.next_run_at)}
                        </div>
                        <div>
                          Last run {formatWhen(report.last_run_at)} · status {report.last_run_status ?? "never"}
                          {report.last_run_error ? ` · ${report.last_run_error}` : ""}
                        </div>
                      </div>
                      {canScheduledManage ? (
                        <div className="inventory-record-actions">
                          <button
                            type="button"
                            className="secondary-button"
                            disabled={busy}
                            onClick={() =>
                              void act(async () => {
                                await updateScheduledReport(
                                  organisationId,
                                  report.id,
                                  { enabled: !report.enabled },
                                  csrf,
                                );
                                await loadAll();
                              }, report.enabled ? "Schedule disabled." : "Schedule enabled.")
                            }
                          >
                            {report.enabled ? "Disable" : "Enable"}
                          </button>
                          <button
                            type="button"
                            className="secondary-button"
                            disabled={busy}
                            onClick={() =>
                              void act(async () => {
                                await runScheduledReportNow(organisationId, report.id, csrf);
                                await loadAll();
                              }, "Report execution queued.")
                            }
                          >
                            Run now
                          </button>
                          <button
                            type="button"
                            className="secondary-button"
                            disabled={busy}
                            onClick={() =>
                              void act(async () => {
                                await deleteScheduledReport(organisationId, report.id, csrf);
                                await loadAll();
                              }, "Schedule deleted.")
                            }
                          >
                            Delete
                          </button>
                        </div>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
              <h3>Recent executions</h3>
              {executions.length === 0 ? (
                <p>No scheduled report executions yet.</p>
              ) : (
                <ul className="inventory-list">
                  {executions.map((execution) => {
                    const report = reports.find((item) => item.id === execution.scheduled_report_id);
                    return (
                      <li key={execution.id} className="inventory-record">
                        <div>
                          <strong>{report?.name ?? execution.scheduled_report_id}</strong> · {execution.status} ·
                          scheduled {formatWhen(execution.scheduled_at)} · emails {execution.email_count} · retries{" "}
                          {execution.retry_count}
                          <div>
                            Started {formatWhen(execution.started_at)} · completed {formatWhen(execution.completed_at)}
                            {execution.row_count !== null ? ` · rows ${execution.row_count}` : ""}
                            {execution.error ? ` · ${execution.error}` : ""}
                          </div>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          </div>
        </>
      ) : null}
    </main>
  );
}
