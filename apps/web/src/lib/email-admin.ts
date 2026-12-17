import { ApiError, type ApiFieldErrors, type InventoryAccess } from "@/lib/inventory";

export type EmailAccess = InventoryAccess;

export type EmailProviderType = "smtp" | "sendgrid" | "mailgun" | "ses" | "brevo" | "resend";
export type EmailProviderHealth = "healthy" | "unverified" | "error" | "disabled";

export type EmailProvider = {
  id: string;
  organisation_id: string;
  name: string;
  type: EmailProviderType;
  status: string;
  health: EmailProviderHealth;
  priority: number;
  config: Record<string, unknown>;
  credentials_hint: string | null;
  has_credentials: boolean;
  sender_name: string | null;
  sender_address: string;
  reply_to_address: string | null;
  verified_at: string | null;
  verification_error: string | null;
  last_used_at: string | null;
  created_at: string;
  updated_at: string;
};

export type EmailProviderInput = {
  name: string;
  type: EmailProviderType;
  config: Record<string, unknown>;
  credentials: Record<string, unknown>;
  sender_name?: string | null;
  sender_address: string;
  reply_to_address?: string | null;
  priority?: number;
};

export type EmailProviderPatch = Partial<
  Pick<EmailProviderInput, "name" | "config" | "credentials" | "sender_name" | "sender_address" | "reply_to_address" | "priority">
>;

export type EmailProviderVerifyResult = {
  provider: EmailProvider;
  verification_ok: boolean;
  error_code: string | null;
  response_status: number | null;
};

export type EmailProviderTestSendResult = {
  provider: EmailProvider;
  delivered: boolean;
  error_code: string | null;
  response_status: number | null;
};

export type FallbackPolicy = "platform_if_available" | "fail" | "queue";

export type EmailRoutingPolicy = {
  id: string;
  organisation_id: string;
  category: string;
  primary_provider_id: string | null;
  fallback_provider_id: string | null;
  fallback_policy: FallbackPolicy;
  enabled: boolean;
  updated_at: string;
};

export type EmailOutboxStatus = "pending" | "processing" | "delivered" | "failed" | "dead";

export type EmailOutboxItem = {
  id: string;
  organisation_id: string;
  notification_id: string | null;
  category: string;
  recipient_email: string;
  recipient_name: string | null;
  subject: string;
  provider_id: string | null;
  provider_type: string | null;
  sender_name: string;
  sender_address: string;
  reply_to_address: string | null;
  status: EmailOutboxStatus;
  attempts: number;
  max_attempts: number;
  next_attempt_at: string;
  last_error: string | null;
  last_response_status: number | null;
  provider_message_id: string | null;
  sent_at: string | null;
  created_at: string;
  updated_at: string;
  dedupe_key: string | null;
  template_id: string | null;
  template_version: number | null;
  routing_policy_id: string | null;
  last_attempt_at: string | null;
  fallback_used: boolean;
  fallback_reason: string | null;
};

export type EmailOutboxList = {
  items: EmailOutboxItem[];
  total: number;
  limit: number;
  offset: number;
};

export type WorkerHeartbeat = {
  worker_id: string;
  status: string;
  started_at: string | null;
  last_poll_at: string;
  last_success_at: string | null;
  polls: number;
  claimed: number;
  delivered: number;
  failed: number;
  dead: number;
  lost_lease: number;
  released: number;
  tenant_failures: number;
  discovery_failures: number;
  last_error_type: string | null;
};

export type OperationsOverview = {
  server_time: string;
  outbox_counts: Record<string, number>;
  outbox_due: number;
  outbox_oldest_pending_at: string | null;
  delivered_24h: number;
  failed_24h: number;
  worker_jobs_counts: Record<string, number>;
  worker_jobs_by_type: Record<string, number>;
  scheduled_enabled: number;
  scheduled_due: number;
  scheduled_by_last_status: Record<string, number>;
  provider_counts: Record<string, number>;
  workers: WorkerHeartbeat[];
};

export type ReportType = "incident_summary" | "service_health" | "operational_summary";

export type ScheduledReport = {
  id: string;
  organisation_id: string;
  name: string;
  description: string | null;
  report_type: ReportType;
  report_config: Record<string, unknown>;
  schedule_cron: string;
  schedule_timezone: string;
  email_recipients: string[];
  email_template_category: string | null;
  enabled: boolean;
  last_run_at: string | null;
  last_run_status: string | null;
  last_run_error: string | null;
  next_run_at: string | null;
  created_at: string;
  updated_at: string;
};

export type ScheduledReportInput = {
  name: string;
  description?: string | null;
  report_type: ReportType;
  report_config?: Record<string, unknown>;
  schedule_cron: string;
  schedule_timezone: string;
  email_recipients: string[];
  email_template_category?: string | null;
  enabled: boolean;
};

export type ScheduledReportExecution = {
  id: string;
  organisation_id: string;
  scheduled_report_id: string;
  scheduled_at: string;
  started_at: string;
  completed_at: string | null;
  status: string;
  row_count: number | null;
  error: string | null;
  retry_count: number;
  result_summary: Record<string, unknown>;
  email_count: number;
};

export type OutboxFilters = {
  status?: EmailOutboxStatus;
  category?: string;
  provider_id?: string;
  recipient?: string;
  from?: string;
  to?: string;
  limit?: number;
  offset?: number;
};

type RequestOptions = {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  csrf?: string;
  signal?: AbortSignal;
};

const CODE_MESSAGES: Record<string, string> = {
  CSRF_REJECTED: "Your security token is no longer valid. Refresh the page and try again.",
  CSRF_MISSING: "Your security token is missing. Refresh the page and try again.",
  INVALID_PRIORITY: "Priority must be between 0 and 1000.",
  INVALID_RECIPIENT_EMAIL: "Enter a valid recipient email address.",
  INVALID_SCHEDULE_CRON: "Use a five-field cron expression, for example 0 8 * * *.",
  INVALID_SCHEDULE_TIMEZONE: "Use UTC or an IANA timezone such as Europe/London.",
  INVALID_REPORT_TYPE: "Choose a supported report type.",
  INVALID_EMAIL_RECIPIENTS: "Add at least one valid recipient email address.",
  INVALID_NAME: "Enter a name between 1 and 120 characters.",
  INVALID_DESCRIPTION: "Description must be 500 characters or fewer.",
  SCHEDULED_REPORT_HAS_EXECUTIONS: "This schedule has execution history and cannot be deleted. Disable it instead.",
  SCHEDULED_REPORT_NOT_FOUND: "That scheduled report no longer exists.",
  PROVIDER_DISABLED: "Enable the provider before testing it.",
  PROVIDER_NOT_FOUND: "That email provider no longer exists.",
  DUPLICATE_PROVIDER_NAME: "An email provider with this name already exists.",
  INVALID_SENDER_ADDRESS: "Enter a valid sender email address.",
  PROVIDER_CAPABILITY_UNSUPPORTED: "This provider does not support that capability.",
  MESSAGE_NOT_RETRYABLE: "Only failed or dead messages can be retried.",
  MESSAGE_NOT_FOUND: "That message no longer exists.",
  NO_PROVIDER_AVAILABLE: "No verified or configured email provider is available.",
  INVALID_DATE_RANGE: "The starting date must be before the ending date.",
  TENANT_UNAVAILABLE: "The organisation service is temporarily unavailable. Try again shortly.",
  SERVICE_UNAVAILABLE: "The service is temporarily unavailable. Try again shortly.",
};

const PROVIDER_VERIFICATION_MESSAGES: Record<string, string> = {
  invalid_sender_address: "Enter the exact sender email address configured with the provider.",
  sender_domain_not_configured: "Add this sender domain to the provider account before verifying it.",
  sender_domain_not_verified: "Complete the provider's domain verification and SPF/DKIM authentication, then try again.",
  sender_domain_not_enabled: "Enable sending for this domain in the Resend account, then try again.",
  sender_not_verified: "Verify this exact sender address in Brevo, then try again.",
};

export function providerVerificationErrorMessage(errorCode: string | null | undefined): string | null {
  if (!errorCode) return null;
  return PROVIDER_VERIFICATION_MESSAGES[errorCode] ?? `Provider verification failed (${errorCode}).`;
}

type ErrorPayload = { detail?: unknown };

function errorCodeFromDetail(detail: unknown): string | null {
  if (typeof detail === "string") return detail.toUpperCase();
  if (detail && typeof detail === "object") {
    const value = detail as { code?: unknown; error_code?: unknown };
    if (typeof value.code === "string") return value.code.toUpperCase();
    if (typeof value.error_code === "string") return value.error_code.toUpperCase();
  }
  return null;
}

function fieldErrorsFromDetail(detail: unknown): ApiFieldErrors {
  const fields: ApiFieldErrors = {};
  if (Array.isArray(detail)) {
    for (const entry of detail) {
      if (!entry || typeof entry !== "object") continue;
      const item = entry as { loc?: unknown; msg?: unknown };
      if (!Array.isArray(item.loc)) continue;
      const key = item.loc[item.loc.length - 1];
      if (typeof key === "string") fields[key] = typeof item.msg === "string" ? item.msg : "Invalid value.";
    }
  }
  return fields;
}

function apiError(status: number, payload: ErrorPayload | null): ApiError {
  const detail = payload?.detail;
  if (status === 422) {
    const fields = fieldErrorsFromDetail(detail);
    const code = errorCodeFromDetail(detail);
    const message = code && CODE_MESSAGES[code]
      ? CODE_MESSAGES[code]
      : Object.values(fields)[0] ?? "Check the highlighted fields and try again.";
    return new ApiError(status, code ?? "VALIDATION_ERROR", message, fields);
  }
  const code = errorCodeFromDetail(detail) ?? `HTTP_${status}`;
  const message = CODE_MESSAGES[code] ?? (typeof detail === "string" ? detail : "Something went wrong. Try again shortly.");
  return new ApiError(status, code, message);
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    if (!options.csrf) throw new ApiError(0, "CSRF_MISSING", "Your security token is missing. Refresh the page and try again.");
    headers["X-CSRF-Token"] = options.csrf;
  }
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      credentials: "same-origin",
      cache: "no-store",
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "NETWORK_ERROR", "We could not reach the service. Check your connection and try again.");
  }
  if (response.status === 204) return undefined as T;
  let payload: ErrorPayload | null = null;
  try {
    payload = (await response.json()) as ErrorPayload;
  } catch {
    payload = null;
  }
  if (!response.ok) throw apiError(response.status, payload);
  return payload as T;
}

function orgPath(organisationId: string, suffix: string): string {
  return `/api/v1/organisations/${encodeURIComponent(organisationId)}/${suffix}`;
}

export function fetchEmailAccess(organisationId: string, signal?: AbortSignal): Promise<EmailAccess> {
  return request<EmailAccess>(orgPath(organisationId, "email/access"), { signal });
}

export function listEmailProviders(organisationId: string, signal?: AbortSignal): Promise<EmailProvider[]> {
  return request<EmailProvider[]>(orgPath(organisationId, "email/providers"), { signal });
}

export function createEmailProvider(organisationId: string, input: EmailProviderInput, csrf: string): Promise<EmailProvider> {
  return request<EmailProvider>(orgPath(organisationId, "email/providers"), { method: "POST", body: input, csrf });
}

export function updateEmailProvider(organisationId: string, providerId: string, input: EmailProviderPatch, csrf: string): Promise<EmailProvider> {
  return request<EmailProvider>(orgPath(organisationId, `email/providers/${encodeURIComponent(providerId)}`), {
    method: "PATCH",
    body: input,
    csrf,
  });
}

export function disableEmailProvider(organisationId: string, providerId: string, csrf: string): Promise<EmailProvider> {
  return request<EmailProvider>(orgPath(organisationId, `email/providers/${encodeURIComponent(providerId)}`), {
    method: "DELETE",
    csrf,
  });
}

export function enableEmailProvider(organisationId: string, providerId: string, csrf: string): Promise<EmailProvider> {
  return request<EmailProvider>(orgPath(organisationId, `email/providers/${encodeURIComponent(providerId)}/enable`), {
    method: "POST",
    csrf,
  });
}

export function verifyEmailProvider(organisationId: string, providerId: string, csrf: string): Promise<EmailProviderVerifyResult> {
  return request<EmailProviderVerifyResult>(orgPath(organisationId, `email/providers/${encodeURIComponent(providerId)}/verify`), {
    method: "POST",
    csrf,
  });
}

export function testSendEmailProvider(organisationId: string, providerId: string, recipientEmail: string, csrf: string): Promise<EmailProviderTestSendResult> {
  return request<EmailProviderTestSendResult>(orgPath(organisationId, `email/providers/${encodeURIComponent(providerId)}/test-send`), {
    method: "POST",
    body: { recipient_email: recipientEmail },
    csrf,
  });
}

export function listEmailRoutingPolicies(organisationId: string, signal?: AbortSignal): Promise<{ items: EmailRoutingPolicy[] }> {
  return request<{ items: EmailRoutingPolicy[] }>(orgPath(organisationId, "email/routing"), { signal });
}

export function upsertEmailRoutingPolicy(
  organisationId: string,
  category: string,
  input: { primary_provider_id: string | null; fallback_provider_id: string | null; fallback_policy: FallbackPolicy; enabled: boolean },
  csrf: string,
): Promise<EmailRoutingPolicy> {
  return request<EmailRoutingPolicy>(orgPath(organisationId, `email/routing/${encodeURIComponent(category)}`), {
    method: "PUT",
    body: input,
    csrf,
  });
}

export function listEmailOutbox(organisationId: string, filters: OutboxFilters = {}, signal?: AbortSignal): Promise<EmailOutboxList> {
  const query = new URLSearchParams();
  if (filters.status) query.set("status", filters.status);
  if (filters.category) query.set("category", filters.category);
  if (filters.provider_id) query.set("provider_id", filters.provider_id);
  if (filters.recipient?.trim()) query.set("recipient", filters.recipient.trim());
  if (filters.from) query.set("from", filters.from);
  if (filters.to) query.set("to", filters.to);
  query.set("limit", String(filters.limit ?? 50));
  query.set("offset", String(filters.offset ?? 0));
  return request<EmailOutboxList>(`${orgPath(organisationId, "email/outbox")}?${query.toString()}`, { signal });
}

export function retryEmailOutbox(organisationId: string, outboxId: string, csrf: string): Promise<EmailOutboxItem> {
  return request<EmailOutboxItem>(orgPath(organisationId, `email/outbox/${encodeURIComponent(outboxId)}/retry`), {
    method: "POST",
    csrf,
  });
}

export function processDueEmail(organisationId: string, csrf: string): Promise<{ attempted: number; delivered: number; failed: number; dead: number }> {
  return request(orgPath(organisationId, "email/process-due"), { method: "POST", csrf });
}

export function fetchEmailOperations(organisationId: string, signal?: AbortSignal): Promise<OperationsOverview> {
  return request<OperationsOverview>(orgPath(organisationId, "email/operations"), { signal });
}

export function listScheduledReports(organisationId: string, signal?: AbortSignal): Promise<{ items: ScheduledReport[] }> {
  return request<{ items: ScheduledReport[] }>(orgPath(organisationId, "scheduled-reports"), { signal });
}

export function createScheduledReport(organisationId: string, input: ScheduledReportInput, csrf: string): Promise<ScheduledReport> {
  return request<ScheduledReport>(orgPath(organisationId, "scheduled-reports"), { method: "POST", body: input, csrf });
}

export function updateScheduledReport(
  organisationId: string,
  reportId: string,
  input: Partial<ScheduledReportInput>,
  csrf: string,
): Promise<ScheduledReport> {
  return request<ScheduledReport>(orgPath(organisationId, `scheduled-reports/${encodeURIComponent(reportId)}`), {
    method: "PATCH",
    body: input,
    csrf,
  });
}

export function deleteScheduledReport(organisationId: string, reportId: string, csrf: string): Promise<void> {
  return request<void>(orgPath(organisationId, `scheduled-reports/${encodeURIComponent(reportId)}`), {
    method: "DELETE",
    csrf,
  });
}

export function runScheduledReportNow(organisationId: string, reportId: string, csrf: string): Promise<ScheduledReportExecution> {
  return request<ScheduledReportExecution>(orgPath(organisationId, `scheduled-reports/${encodeURIComponent(reportId)}/run`), {
    method: "POST",
    csrf,
  });
}

export function listScheduledReportExecutions(
  organisationId: string,
  params: { reportId?: string; limit?: number } = {},
  signal?: AbortSignal,
): Promise<{ items: ScheduledReportExecution[] }> {
  const query = new URLSearchParams();
  if (params.reportId) query.set("report_id", params.reportId);
  query.set("limit", String(params.limit ?? 50));
  return request<{ items: ScheduledReportExecution[] }>(
    `${orgPath(organisationId, "scheduled-reports/executions")}?${query.toString()}`,
    { signal },
  );
}
