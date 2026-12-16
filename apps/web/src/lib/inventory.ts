export type SiteStatus = "active" | "archived";
export type AssetType = "server" | "network" | "storage" | "endpoint" | "other";
export type AssetStatus = "active" | "maintenance" | "archived";

export type Site = {
  id: string;
  organisation_id: string;
  name: string;
  address: string | null;
  status: SiteStatus;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
};

export type Asset = {
  id: string;
  organisation_id: string;
  site_id: string | null;
  name: string;
  asset_type: AssetType;
  status: AssetStatus;
  hostname: string | null;
  serial_number: string | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
  custodian_member_id: string | null;
  custodian_label: string | null;
};

export type ListResponse<T> = {
  items: T[];
  // Total matching records (all pages) when the endpoint provides it.
  // Optional for backward compatibility with endpoints/stubs that do not.
  total?: number;
  limit: number;
  offset: number;
};

export type InventoryAccess = {
  organisation_id: string;
  name: string;
  slug: string;
  role: string;
  permissions: string[];
};

export type SessionState = {
  authenticated: boolean;
  account_id?: string;
  csrf_token?: string;
};

export type SiteInput = {
  name: string;
  address?: string | null;
};

export type AssetInput = {
  name: string;
  asset_type: AssetType;
  status: Exclude<AssetStatus, "archived">;
  site_id: string | null;
  hostname?: string | null;
  serial_number?: string | null;
};

export type AssetPatch = Partial<AssetInput>;

export type MemberRole = "owner" | "admin" | "member" | "viewer";
export type MemberStatus = "active" | "invited" | "suspended" | "removed";

export type Member = {
  id: string;
  organisation_id: string;
  email: string;
  display_name: string | null;
  role: MemberRole;
  status: MemberStatus;
  linked: boolean;
  is_self: boolean;
  created_at: string;
  updated_at: string;
};

export type OrganisationDetails = {
  id: string;
  name: string;
  slug: string;
  status: string;
  created_at: string;
  updated_at: string;
  role: string;
  permissions: string[];
};

export type MemberInput = {
  identity_subject: string;
  email: string;
  display_name?: string | null;
  role: MemberRole;
};

export type MemberPatch = {
  role?: MemberRole;
  status?: MemberStatus;
  display_name?: string | null;
  email?: string;
};

export type ApiFieldErrors = Record<string, string>;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fieldErrors: ApiFieldErrors;

  constructor(
    status: number,
    code: string,
    message: string,
    fieldErrors: ApiFieldErrors = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fieldErrors = fieldErrors;
  }
}

const CODE_MESSAGES: Record<string, string> = {
  NOT_FOUND: "This record no longer exists.",
  DUPLICATE_NAME: "A record with this name already exists.",
  SITE_HAS_ACTIVE_ASSETS:
    "This site still has active assets. Reassign or archive them before archiving the site.",
  RECORD_ARCHIVED: "Archived records are read-only. Restore it before editing.",
  RECORD_NOT_ARCHIVED: "This record is already active.",
  SITE_ARCHIVED:
    "This asset's site is archived. Restore the site before restoring the asset.",
  INVALID_SITE: "Choose an active site in this organisation.",
  INVALID_STATUS: "That status is not supported.",
  CONSTRAINT_VIOLATION:
    "The record could not be saved because it conflicts with an inventory rule.",
  CSRF_REJECTED:
    "Your security token is no longer valid. Refresh the page and try again.",
  SERVICE_UNAVAILABLE: "The service is temporarily unavailable. Try again shortly.",
  TENANT_UNAVAILABLE:
    "The organisation service is temporarily unavailable. Try again shortly.",
  DUPLICATE_MEMBER:
    "A member with this identity subject or email already exists in this organisation.",
  CANNOT_MODIFY_SELF:
    "You cannot change your own membership. Ask another administrator for help.",
  LAST_OWNER:
    "This is the last active owner. Assign another owner before changing this membership.",
  EMPTY_UPDATE: "No changes were provided.",
  INVALID_ROLE: "That role is not supported.",
  INVALID_CUSTODIAN: "Choose an active member of this organisation as custodian.",
  TRANSFER_PENDING:
    "Another transfer is already pending for this asset. Complete or cancel it first.",
  TRANSFER_NOT_PENDING: "This transfer is no longer pending.",
  STALE_TRANSFER:
    "The asset changed since this transfer was initiated. Start a new transfer instead.",
  NO_CHANGE:
    "Choose a different custodian or site. This transfer would not change anything.",
  INVALID_FILTER: "One of the audit filters is not valid. Check the values and try again.",
  INVALID_DATE_RANGE: "The starting date must be before the ending date.",
  DUPLICATE_IDENTIFIER: "A service with this identifier already exists in this organisation.",
  INVALID_IDENTIFIER: "Use lowercase letters, digits and hyphens (2-63 characters).",
  INVALID_OWNER: "Choose an active member of this organisation as the service owner.",
  INVALID_ASSET: "Choose assets that belong to this organisation.",
  INVALID_ENVIRONMENT: "That environment is not supported.",
  INVALID_CRITICALITY: "That criticality is not supported.",
  SOURCE_REVOKED: "That monitoring source has been revoked.",
};

type ErrorPayload = {
  detail?: unknown;
};

type ValidationItem = {
  loc?: unknown;
  msg?: unknown;
};

function messageForCode(code: string): string {
  return CODE_MESSAGES[code] ?? "The request could not be completed. Try again.";
}

function errorCodeFromDetail(detail: unknown): string | null {
  if (typeof detail === "string") {
    return detail.trim().toUpperCase().replace(/\s+/g, "_") || null;
  }
  if (detail && typeof detail === "object" && "code" in detail) {
    const code = (detail as { code?: unknown }).code;
    if (typeof code === "string" && code.length > 0) return code;
  }
  return null;
}

function validationErrors(detail: unknown): { fields: ApiFieldErrors; message: string } {
  const fields: ApiFieldErrors = {};
  const messages: string[] = [];
  if (Array.isArray(detail)) {
    for (const item of detail as ValidationItem[]) {
      const message = typeof item.msg === "string" ? item.msg : "Invalid value";
      const loc = Array.isArray(item.loc) ? item.loc : [];
      const field = [...loc].reverse().find((part) => typeof part === "string");
      if (typeof field === "string" && field !== "body") {
        fields[field] = message;
      } else {
        messages.push(message);
      }
    }
  }
  return {
    fields,
    message: messages[0] ?? "Please correct the highlighted fields.",
  };
}

function apiError(status: number, payload: ErrorPayload | null): ApiError {
  if (status === 401) {
    return new ApiError(
      status,
      "AUTH_REQUIRED",
      "Your session has expired. Sign in again to continue.",
    );
  }
  if (status === 403) {
    const code = errorCodeFromDetail(payload?.detail) ?? "FORBIDDEN";
    if (code === "FORBIDDEN") {
      return new ApiError(status, code, "You do not have permission to do that.");
    }
    return new ApiError(status, code, messageForCode(code));
  }
  if (status === 422 && Array.isArray(payload?.detail)) {
    const { fields, message } = validationErrors(payload.detail);
    return new ApiError(status, "VALIDATION_ERROR", message, fields);
  }
  const code = errorCodeFromDetail(payload?.detail) ?? `HTTP_${status}`;
  return new ApiError(status, code, messageForCode(code));
}

type RequestOptions = {
  method?: "GET" | "POST" | "PATCH" | "PUT";
  body?: unknown;
  csrf?: string;
  signal?: AbortSignal;
};

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    if (!options.csrf) {
      throw new ApiError(
        0,
        "CSRF_MISSING",
        "Your security token is missing. Refresh the page and try again.",
      );
    }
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
    throw new ApiError(
      0,
      "NETWORK_ERROR",
      "We could not reach the service. Check your connection and try again.",
    );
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

function organisationPath(organisationId: string, suffix: string): string {
  return `/api/v1/organisations/${encodeURIComponent(organisationId)}/${suffix}`;
}

export function fetchSession(signal?: AbortSignal): Promise<SessionState> {
  return request<SessionState>("/api/v1/auth/session", { signal });
}

export function fetchInventoryAccess(
  organisationId: string,
  signal?: AbortSignal,
): Promise<InventoryAccess> {
  return request<InventoryAccess>(
    organisationPath(organisationId, "inventory/access"),
    { signal },
  );
}

export function listSites(
  organisationId: string,
  params: { status?: SiteStatus; limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<ListResponse<Site>> {
  const query = new URLSearchParams();
  if (params.status) query.set("status", params.status);
  query.set("limit", String(params.limit ?? 20));
  query.set("offset", String(params.offset ?? 0));
  return request<ListResponse<Site>>(
    `${organisationPath(organisationId, "sites")}?${query.toString()}`,
    { signal },
  );
}

export function createSite(
  organisationId: string,
  input: SiteInput,
  csrf: string,
): Promise<Site> {
  return request<Site>(organisationPath(organisationId, "sites"), {
    method: "POST",
    body: input,
    csrf,
  });
}

export function updateSite(
  organisationId: string,
  siteId: string,
  input: SiteInput,
  csrf: string,
): Promise<Site> {
  return request<Site>(
    organisationPath(organisationId, `sites/${encodeURIComponent(siteId)}`),
    { method: "PATCH", body: input, csrf },
  );
}

export function archiveSite(
  organisationId: string,
  siteId: string,
  csrf: string,
): Promise<Site> {
  return request<Site>(
    organisationPath(
      organisationId,
      `sites/${encodeURIComponent(siteId)}/archive`,
    ),
    { method: "POST", csrf },
  );
}

export function restoreSite(
  organisationId: string,
  siteId: string,
  csrf: string,
): Promise<Site> {
  return request<Site>(
    organisationPath(
      organisationId,
      `sites/${encodeURIComponent(siteId)}/restore`,
    ),
    { method: "POST", csrf },
  );
}

export function listAssets(
  organisationId: string,
  params: {
    status?: Exclude<AssetStatus, "archived">;
    siteId?: string;
    search?: string;
    limit?: number;
    offset?: number;
  } = {},
  signal?: AbortSignal,
): Promise<ListResponse<Asset>> {
  const query = new URLSearchParams();
  if (params.status) query.set("status", params.status);
  if (params.siteId) query.set("site_id", params.siteId);
  const search = params.search?.trim();
  if (search) query.set("search", search);
  query.set("limit", String(params.limit ?? 20));
  query.set("offset", String(params.offset ?? 0));
  return request<ListResponse<Asset>>(
    `${organisationPath(organisationId, "assets")}?${query.toString()}`,
    { signal },
  );
}

export function createAsset(
  organisationId: string,
  input: AssetInput,
  csrf: string,
): Promise<Asset> {
  return request<Asset>(organisationPath(organisationId, "assets"), {
    method: "POST",
    body: input,
    csrf,
  });
}

export function updateAsset(
  organisationId: string,
  assetId: string,
  input: AssetPatch,
  csrf: string,
): Promise<Asset> {
  return request<Asset>(
    organisationPath(organisationId, `assets/${encodeURIComponent(assetId)}`),
    { method: "PATCH", body: input, csrf },
  );
}

export function archiveAsset(
  organisationId: string,
  assetId: string,
  csrf: string,
): Promise<Asset> {
  return request<Asset>(
    organisationPath(
      organisationId,
      `assets/${encodeURIComponent(assetId)}/archive`,
    ),
    { method: "POST", csrf },
  );
}

export function restoreAsset(
  organisationId: string,
  assetId: string,
  csrf: string,
): Promise<Asset> {
  return request<Asset>(
    organisationPath(
      organisationId,
      `assets/${encodeURIComponent(assetId)}/restore`,
    ),
    { method: "POST", csrf },
  );
}

export function fetchOrganisation(
  organisationId: string,
  signal?: AbortSignal,
): Promise<OrganisationDetails> {
  return request<OrganisationDetails>(
    organisationPath(organisationId, "organisation"),
    { signal },
  );
}

export function updateOrganisation(
  organisationId: string,
  input: { name: string },
  csrf: string,
): Promise<OrganisationDetails> {
  return request<OrganisationDetails>(
    organisationPath(organisationId, "organisation"),
    { method: "PATCH", body: input, csrf },
  );
}

export function listMembers(
  organisationId: string,
  params: { status?: MemberStatus; limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<ListResponse<Member>> {
  const query = new URLSearchParams();
  if (params.status) query.set("status", params.status);
  query.set("limit", String(params.limit ?? 20));
  query.set("offset", String(params.offset ?? 0));
  return request<ListResponse<Member>>(
    `${organisationPath(organisationId, "members")}?${query.toString()}`,
    { signal },
  );
}

export function createMember(
  organisationId: string,
  input: MemberInput,
  csrf: string,
): Promise<Member> {
  return request<Member>(organisationPath(organisationId, "members"), {
    method: "POST",
    body: input,
    csrf,
  });
}

export function updateMember(
  organisationId: string,
  memberId: string,
  input: MemberPatch,
  csrf: string,
): Promise<Member> {
  return request<Member>(
    organisationPath(
      organisationId,
      `members/${encodeURIComponent(memberId)}`,
    ),
    { method: "PATCH", body: input, csrf },
  );
}

// ------------------------------------------------------- asset transfers

export type TransferStatus = "pending" | "completed" | "cancelled";

export type AssetTransfer = {
  id: string;
  organisation_id: string;
  asset_id: string;
  from_custodian_member_id: string | null;
  to_custodian_member_id: string | null;
  from_custodian_label: string | null;
  to_custodian_label: string | null;
  from_site_id: string | null;
  to_site_id: string | null;
  from_site_label: string | null;
  to_site_label: string | null;
  status: TransferStatus;
  notes: string | null;
  initiated_by_member_id: string;
  initiated_by_label: string | null;
  completed_by_member_id: string | null;
  completed_by_label: string | null;
  cancelled_by_member_id: string | null;
  cancelled_by_label: string | null;
  created_at: string;
  completed_at: string | null;
  cancelled_at: string | null;
};

export type TransferInput = {
  to_custodian_member_id?: string | null;
  to_site_id?: string | null;
  notes?: string | null;
};

export function listTransfers(
  organisationId: string,
  assetId: string,
  signal?: AbortSignal,
): Promise<{ items: AssetTransfer[] }> {
  return request<{ items: AssetTransfer[] }>(
    organisationPath(
      organisationId,
      `assets/${encodeURIComponent(assetId)}/transfers`,
    ),
    { signal },
  );
}

export function initiateTransfer(
  organisationId: string,
  assetId: string,
  input: TransferInput,
  csrf: string,
): Promise<AssetTransfer> {
  return request<AssetTransfer>(
    organisationPath(
      organisationId,
      `assets/${encodeURIComponent(assetId)}/transfers`,
    ),
    { method: "POST", body: input, csrf },
  );
}

export function completeTransfer(
  organisationId: string,
  assetId: string,
  transferId: string,
  csrf: string,
): Promise<AssetTransfer> {
  return request<AssetTransfer>(
    organisationPath(
      organisationId,
      `assets/${encodeURIComponent(assetId)}/transfers/${encodeURIComponent(transferId)}/complete`,
    ),
    { method: "POST", csrf },
  );
}

export function cancelTransfer(
  organisationId: string,
  assetId: string,
  transferId: string,
  csrf: string,
): Promise<AssetTransfer> {
  return request<AssetTransfer>(
    organisationPath(
      organisationId,
      `assets/${encodeURIComponent(assetId)}/transfers/${encodeURIComponent(transferId)}/cancel`,
    ),
    { method: "POST", csrf },
  );
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return "Something went wrong. Try again shortly.";
}

// ------------------------------------------------------------ service registry (MVP 2A)

export function fetchServicesAccess(
  organisationId: string,
  signal?: AbortSignal,
): Promise<InventoryAccess> {
  return request<InventoryAccess>(
    organisationPath(organisationId, "services/access"),
    { signal },
  );
}

export type ServiceStatus = "active" | "archived";
export type ServiceEnvironment = "production" | "staging" | "development";
export type ServiceCriticality = "critical" | "high" | "medium" | "low";
export type ServiceHealth = "healthy" | "degraded" | "unavailable" | "unknown" | "stale";

export type Service = {
  id: string;
  organisation_id: string;
  identifier: string;
  name: string;
  description: string | null;
  category: string;
  environment: ServiceEnvironment;
  criticality: ServiceCriticality;
  owner_member_id: string | null;
  owner_label: string | null;
  primary_site_id: string | null;
  primary_site_name: string | null;
  status: ServiceStatus;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
  asset_ids: string[];
  asset_count: number;
  health_status: ServiceHealth;
  last_severity: string | null;
  last_event_type: string | null;
  last_occurred_at: string | null;
  last_received_at: string | null;
  event_count: number;
};

export type ServiceInput = {
  identifier: string;
  name: string;
  description?: string | null;
  category: string;
  environment: ServiceEnvironment;
  criticality: ServiceCriticality;
  owner_member_id?: string | null;
  primary_site_id?: string | null;
  asset_ids?: string[];
};

export type ServicePatch = Partial<ServiceInput>;

export type ServiceAssetsReplace = { asset_ids: string[] };

export type MonitoringSource = {
  id: string;
  organisation_id: string;
  service_id: string;
  label: string;
  status: "active" | "revoked";
  created_at: string;
  updated_at: string;
  last_used_at: string | null;
};

export type MonitoringSourceCreated = MonitoringSource & { token: string };
export type MonitoringSourceInput = { label: string };

export type MonitoringEvent = {
  id: string;
  organisation_id: string;
  service_id: string;
  asset_id: string | null;
  source_id: string;
  source_event_id: string;
  event_type: "alert" | "heartbeat" | "status_change";
  severity: "ok" | "warning" | "critical";
  message: string | null;
  occurred_at: string;
  received_at: string;
};

export type MonitoringEventListResponse = ListResponse<MonitoringEvent> & { total: number };
export type ServiceListResponse = ListResponse<Service> & { total: number };

export function listServices(
  organisationId: string,
  params: {
    status?: ServiceStatus;
    environment?: ServiceEnvironment;
    search?: string;
    limit?: number;
    offset?: number;
  } = {},
  signal?: AbortSignal,
): Promise<ServiceListResponse> {
  const query = new URLSearchParams();
  if (params.status) query.set("status", params.status);
  if (params.environment) query.set("environment", params.environment);
  const search = params.search?.trim();
  if (search) query.set("search", search);
  query.set("limit", String(params.limit ?? 20));
  query.set("offset", String(params.offset ?? 0));
  return request<ServiceListResponse>(
    `${organisationPath(organisationId, "services")}?${query.toString()}`,
    { signal },
  );
}

export function getService(
  organisationId: string,
  serviceId: string,
  signal?: AbortSignal,
): Promise<Service> {
  return request<Service>(
    organisationPath(organisationId, `services/${encodeURIComponent(serviceId)}`),
    { signal },
  );
}

export function createService(
  organisationId: string,
  input: ServiceInput,
  csrf: string,
): Promise<Service> {
  return request<Service>(organisationPath(organisationId, "services"), {
    method: "POST",
    body: input,
    csrf,
  });
}

export function updateService(
  organisationId: string,
  serviceId: string,
  input: ServicePatch,
  csrf: string,
): Promise<Service> {
  return request<Service>(
    organisationPath(organisationId, `services/${encodeURIComponent(serviceId)}`),
    { method: "PATCH", body: input, csrf },
  );
}

export function archiveService(
  organisationId: string,
  serviceId: string,
  csrf: string,
): Promise<Service> {
  return request<Service>(
    organisationPath(organisationId, `services/${encodeURIComponent(serviceId)}/archive`),
    { method: "POST", csrf },
  );
}

export function restoreService(
  organisationId: string,
  serviceId: string,
  csrf: string,
): Promise<Service> {
  return request<Service>(
    organisationPath(organisationId, `services/${encodeURIComponent(serviceId)}/restore`),
    { method: "POST", csrf },
  );
}

export function replaceServiceAssets(
  organisationId: string,
  serviceId: string,
  input: ServiceAssetsReplace,
  csrf: string,
): Promise<Service> {
  return request<Service>(
    organisationPath(organisationId, `services/${encodeURIComponent(serviceId)}/assets`),
    { method: "POST", body: input, csrf },
  );
}

export function listMonitoringEvents(
  organisationId: string,
  serviceId: string,
  params: { limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<MonitoringEventListResponse> {
  const query = new URLSearchParams();
  query.set("limit", String(params.limit ?? 20));
  query.set("offset", String(params.offset ?? 0));
  return request<MonitoringEventListResponse>(
    `${organisationPath(organisationId, `services/${encodeURIComponent(serviceId)}/monitoring-events`)}?${query.toString()}`,
    { signal },
  );
}

export function listIngestionSources(
  organisationId: string,
  serviceId: string,
  signal?: AbortSignal,
): Promise<MonitoringSource[]> {
  return request<MonitoringSource[]>(
    organisationPath(organisationId, `services/${encodeURIComponent(serviceId)}/ingestion-sources`),
    { signal },
  );
}

export function createIngestionSource(
  organisationId: string,
  serviceId: string,
  input: MonitoringSourceInput,
  csrf: string,
): Promise<MonitoringSourceCreated> {
  return request<MonitoringSourceCreated>(
    organisationPath(organisationId, `services/${encodeURIComponent(serviceId)}/ingestion-sources`),
    { method: "POST", body: input, csrf },
  );
}

export function rotateIngestionSource(
  organisationId: string,
  serviceId: string,
  sourceId: string,
  csrf: string,
): Promise<MonitoringSourceCreated> {
  return request<MonitoringSourceCreated>(
    organisationPath(organisationId, `services/${encodeURIComponent(serviceId)}/ingestion-sources/${encodeURIComponent(sourceId)}/rotate`),
    { method: "POST", csrf },
  );
}

export function revokeIngestionSource(
  organisationId: string,
  serviceId: string,
  sourceId: string,
  csrf: string,
): Promise<MonitoringSource> {
  return request<MonitoringSource>(
    organisationPath(organisationId, `services/${encodeURIComponent(serviceId)}/ingestion-sources/${encodeURIComponent(sourceId)}/revoke`),
    { method: "POST", csrf },
  );
}

export const HEALTH_LABELS: Record<ServiceHealth, string> = {
  healthy: "Healthy",
  degraded: "Degraded",
  unavailable: "Unavailable",
  unknown: "Not monitored",
  stale: "Stale",
};

export const HEALTH_CLASSES: Record<ServiceHealth, string> = {
  healthy: "inventory-badge-active",
  degraded: "inventory-badge-maintenance",
  unavailable: "inventory-badge-archived",
  unknown: "inventory-badge-invited",
  stale: "inventory-badge-suspended",
};

export function healthLabel(health: ServiceHealth): string {
  return HEALTH_LABELS[health];
}

export function healthClass(health: ServiceHealth): string {
  return HEALTH_CLASSES[health];
}

// ------------------------------------------------------------ incidents (MVP 2B)

export function fetchIncidentsAccess(
  organisationId: string,
  signal?: AbortSignal,
): Promise<InventoryAccess> {
  return request<InventoryAccess>(
    organisationPath(organisationId, "incidents/access"),
    { signal },
  );
}

export type IncidentStatus = "open" | "acknowledged" | "investigating" | "resolved" | "closed";
export type IncidentSeverity = "low" | "medium" | "high" | "critical";
export type IncidentSource = "manual" | "monitoring";

export type Incident = {
  id: string;
  organisation_id: string;
  reference: string;
  title: string;
  description: string | null;
  severity: IncidentSeverity;
  status: IncidentStatus;
  service_id: string;
  service_identifier: string | null;
  service_name: string | null;
  site_id: string | null;
  site_name: string | null;
  asset_id: string | null;
  asset_name: string | null;
  source: IncidentSource;
  triggering_event_id: string | null;
  creator_member_id: string | null;
  creator_label: string | null;
  assignee_member_id: string | null;
  assignee_label: string | null;
  acknowledged_at: string | null;
  resolved_at: string | null;
  resolution_summary: string | null;
  closed_at: string | null;
  created_at: string;
  updated_at: string;
  event_count: number;
};

export type IncidentActivity = {
  id: string;
  incident_id: string;
  actor_member_id: string | null;
  actor_label: string | null;
  action: string;
  note: string | null;
  from_status: string | null;
  to_status: string | null;
  from_severity: string | null;
  to_severity: string | null;
  related_event_id: string | null;
  created_at: string;
};

export type IncidentEvent = {
  event_id: string;
  source_event_id: string;
  event_type: string;
  severity: string;
  message: string | null;
  occurred_at: string;
  received_at: string;
  associated_at: string;
};

export type IncidentDetail = Incident & {
  activity: IncidentActivity[];
  events: IncidentEvent[];
};

export type IncidentListResponse = {
  items: Incident[];
  total: number;
  active_total: number;
  high_total: number;
  unassigned_total: number;
  limit: number;
  offset: number;
};

export type IncidentInput = {
  title: string;
  description?: string | null;
  severity: IncidentSeverity;
  service_id: string;
  site_id?: string | null;
  asset_id?: string | null;
  assignee_member_id?: string | null;
};

export function listIncidents(
  organisationId: string,
  params: {
    status?: IncidentStatus;
    severity?: IncidentSeverity;
    serviceId?: string;
    assigneeMemberId?: string;
    unassigned?: boolean;
    search?: string;
    limit?: number;
    offset?: number;
  } = {},
  signal?: AbortSignal,
): Promise<IncidentListResponse> {
  const query = new URLSearchParams();
  if (params.status) query.set("status", params.status);
  if (params.severity) query.set("severity", params.severity);
  if (params.serviceId) query.set("service_id", params.serviceId);
  if (params.assigneeMemberId) query.set("assignee_member_id", params.assigneeMemberId);
  if (params.unassigned) query.set("unassigned", "true");
  const search = params.search?.trim();
  if (search) query.set("search", search);
  query.set("limit", String(params.limit ?? 20));
  query.set("offset", String(params.offset ?? 0));
  return request<IncidentListResponse>(
    `${organisationPath(organisationId, "incidents")}?${query.toString()}`,
    { signal },
  );
}

export function getIncident(
  organisationId: string,
  incidentId: string,
  signal?: AbortSignal,
): Promise<IncidentDetail> {
  return request<IncidentDetail>(
    organisationPath(organisationId, `incidents/${encodeURIComponent(incidentId)}`),
    { signal },
  );
}

export function createIncident(
  organisationId: string,
  input: IncidentInput,
  csrf: string,
): Promise<Incident> {
  return request<Incident>(organisationPath(organisationId, "incidents"), {
    method: "POST",
    body: input,
    csrf,
  });
}

function incidentAction(
  organisationId: string,
  incidentId: string,
  action: string,
  csrf: string,
  body?: unknown,
): Promise<Incident> {
  return request<Incident>(
    organisationPath(
      organisationId,
      `incidents/${encodeURIComponent(incidentId)}/${action}`,
    ),
    { method: "POST", body, csrf },
  );
}

export function acknowledgeIncident(organisationId: string, incidentId: string, csrf: string) {
  return incidentAction(organisationId, incidentId, "acknowledge", csrf);
}

export function startIncidentInvestigation(
  organisationId: string,
  incidentId: string,
  csrf: string,
) {
  return incidentAction(organisationId, incidentId, "start-investigation", csrf);
}

export function assignIncident(
  organisationId: string,
  incidentId: string,
  assigneeMemberId: string | null,
  csrf: string,
) {
  return incidentAction(organisationId, incidentId, "assign", csrf, {
    assignee_member_id: assigneeMemberId,
  });
}

export function setIncidentSeverity(
  organisationId: string,
  incidentId: string,
  severity: IncidentSeverity,
  csrf: string,
) {
  return incidentAction(organisationId, incidentId, "severity", csrf, { severity });
}

export function resolveIncident(
  organisationId: string,
  incidentId: string,
  resolutionSummary: string,
  csrf: string,
) {
  return incidentAction(organisationId, incidentId, "resolve", csrf, {
    resolution_summary: resolutionSummary,
  });
}

export function reopenIncident(
  organisationId: string,
  incidentId: string,
  reason: string | null,
  csrf: string,
) {
  return incidentAction(organisationId, incidentId, "reopen", csrf, { reason });
}

export function closeIncident(organisationId: string, incidentId: string, csrf: string) {
  return incidentAction(organisationId, incidentId, "close", csrf);
}

export function addIncidentNote(
  organisationId: string,
  incidentId: string,
  note: string,
  csrf: string,
): Promise<IncidentActivity> {
  return request<IncidentActivity>(
    organisationPath(
      organisationId,
      `incidents/${encodeURIComponent(incidentId)}/notes`,
    ),
    { method: "POST", body: { note }, csrf },
  );
}

export const INCIDENT_STATUS_LABELS: Record<IncidentStatus, string> = {
  open: "Open",
  acknowledged: "Acknowledged",
  investigating: "Investigating",
  resolved: "Resolved",
  closed: "Closed",
};

export const INCIDENT_STATUS_CLASSES: Record<IncidentStatus, string> = {
  open: "inventory-badge-archived",
  acknowledged: "inventory-badge-invited",
  investigating: "inventory-badge-maintenance",
  resolved: "inventory-badge-active",
  closed: "inventory-badge-suspended",
};

export const INCIDENT_SEVERITY_LABELS: Record<IncidentSeverity, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  critical: "Critical",
};

export const INCIDENT_SEVERITY_CLASSES: Record<IncidentSeverity, string> = {
  low: "inventory-badge-active",
  medium: "inventory-badge-invited",
  high: "inventory-badge-maintenance",
  critical: "inventory-badge-archived",
};

export function incidentStatusLabel(status: IncidentStatus): string {
  return INCIDENT_STATUS_LABELS[status];
}

export function incidentStatusClass(status: IncidentStatus): string {
  return INCIDENT_STATUS_CLASSES[status];
}

export function incidentSeverityLabel(severity: IncidentSeverity): string {
  return INCIDENT_SEVERITY_LABELS[severity];
}

export function incidentSeverityClass(severity: IncidentSeverity): string {
  return INCIDENT_SEVERITY_CLASSES[severity];
}

export const INCIDENT_ACTIVITY_LABELS: Record<string, string> = {
  created: "Created",
  acknowledged: "Acknowledged",
  investigation_started: "Investigation started",
  investigation_note: "Investigation note",
  assignment_changed: "Assignment changed",
  severity_changed: "Severity changed",
  resolved: "Resolved",
  reopened: "Reopened",
  closed: "Closed",
  monitoring_event_associated: "Monitoring event associated",
  monitoring_recovery_observed: "Recovery event observed (not auto-resolved)",
};

export function incidentActivityLabel(action: string): string {
  return INCIDENT_ACTIVITY_LABELS[action] ?? action;
}

// ------------------------------------------------------------ audit viewer

export type AuditEvent = {
  id: string;
  organisation_id: string;
  actor_member_id: string | null;
  actor_label: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  request_id: string | null;
  details: Record<string, unknown>;
  occurred_at: string;
};

export type AuditFilters = {
  action?: string;
  entity_type?: string;
  entity_id?: string;
  actor_member_id?: string;
  occurred_from?: string;
  occurred_to?: string;
};

export type AuditSummary = {
  total_events: number;
  events_last_24_hours: number;
  events_last_7_days: number;
  events_last_30_days: number;
  distinct_actions: number;
  first_event_at: string | null;
  last_event_at: string | null;
  by_action: { name: string; count: number }[];
  by_entity_type: { name: string; count: number }[];
  by_actor: { actor_member_id: string | null; actor_label: string | null; count: number }[];
};

function auditQuery(filters: AuditFilters): URLSearchParams {
  const query = new URLSearchParams();
  if (filters.action?.trim()) query.set("action", filters.action.trim());
  if (filters.entity_type?.trim()) query.set("entity_type", filters.entity_type.trim());
  if (filters.entity_id?.trim()) query.set("entity_id", filters.entity_id.trim());
  if (filters.actor_member_id?.trim())
    query.set("actor_member_id", filters.actor_member_id.trim());
  if (filters.occurred_from) query.set("occurred_from", filters.occurred_from);
  if (filters.occurred_to) query.set("occurred_to", filters.occurred_to);
  return query;
}

export function listAuditEvents(
  organisationId: string,
  params: AuditFilters & { limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<ListResponse<AuditEvent> & { total: number }> {
  const query = auditQuery(params);
  query.set("limit", String(params.limit ?? 20));
  query.set("offset", String(params.offset ?? 0));
  return request<ListResponse<AuditEvent> & { total: number }>(
    `${organisationPath(organisationId, "audit/events")}?${query.toString()}`,
    { signal },
  );
}

export function fetchAuditSummary(
  organisationId: string,
  signal?: AbortSignal,
): Promise<AuditSummary> {
  return request<AuditSummary>(
    organisationPath(organisationId, "audit/summary"),
    { signal },
  );
}

export async function downloadAuditExport(
  organisationId: string,
  filters: AuditFilters = {},
): Promise<Blob> {
  const query = auditQuery(filters);
  const suffix = query.toString();
  let response: Response;
  try {
    response = await fetch(
      `${organisationPath(organisationId, "audit/export.csv")}${suffix ? `?${suffix}` : ""}`,
      { credentials: "same-origin", cache: "no-store", headers: { Accept: "text/csv" } },
    );
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "We could not reach the service. Check your connection and try again.");
  }
  if (!response.ok) {
    let payload: ErrorPayload | null = null;
    try {
      payload = (await response.json()) as ErrorPayload;
    } catch {
      payload = null;
    }
    throw apiError(response.status, payload);
  }
  return response.blob();
}

// ------------------------------------------------------------ notifications & reports (MVP 2C)

export function fetchNotificationsAccess(
  organisationId: string,
  signal?: AbortSignal,
): Promise<InventoryAccess> {
  return request<InventoryAccess>(
    organisationPath(organisationId, "notifications/access"),
    { signal },
  );
}

export function fetchReportsAccess(
  organisationId: string,
  signal?: AbortSignal,
): Promise<InventoryAccess> {
  return request<InventoryAccess>(
    organisationPath(organisationId, "reports/access"),
    { signal },
  );
}

export type NotificationCategory = "incidents" | "assignments" | "health";

export type OrgNotification = {
  id: string;
  organisation_id: string;
  recipient_member_id: string;
  recipient_label: string | null;
  category: NotificationCategory;
  event_type: string;
  title: string;
  message: string;
  incident_id: string | null;
  incident_reference: string | null;
  service_id: string | null;
  service_identifier: string | null;
  service_name: string | null;
  read_at: string | null;
  created_at: string;
};

export type NotificationListResponse = {
  items: OrgNotification[];
  total: number;
  unread_total: number;
  limit: number;
  offset: number;
};

export type NotificationPreferences = {
  organisation_id: string;
  member_id: string;
  member_label: string | null;
  incidents_enabled: boolean;
  assignments_enabled: boolean;
  health_enabled: boolean;
  updated_at: string;
};

export type ReportFilters = {
  from?: string;
  to?: string;
  serviceId?: string;
  severity?: IncidentSeverity;
  status?: IncidentStatus;
  siteId?: string;
};

export type ReportNameCount = {
  name: string | null;
  count: number;
  avg_resolution_hours: number | null;
};

export type ReportSummary = {
  organisation_id: string;
  period_from: string;
  period_to: string;
  services_total: number;
  services_monitored: number;
  services_unmonitored: number;
  health_distribution: {
    healthy: number;
    degraded: number;
    unavailable: number;
    unknown: number;
    stale: number;
  };
  incidents_active: number;
  incidents_unassigned: number;
  incidents_by_status: ReportNameCount[];
  incidents_by_severity_active: ReportNameCount[];
  incidents_created_in_period: number;
  incidents_resolved_in_period: number;
  avg_resolution_hours: number | null;
  incidents_by_service_in_period: {
    service_id: string;
    service_name: string | null;
    service_identifier: string | null;
    count: number;
  }[];
  trend: { day: string; created: number; resolved: number }[];
};

export function reportQuery(filters: ReportFilters = {}): URLSearchParams {
  const query = new URLSearchParams();
  if (filters.from) query.set("from", filters.from);
  if (filters.to) query.set("to", filters.to);
  if (filters.serviceId) query.set("service_id", filters.serviceId);
  if (filters.severity) query.set("severity", filters.severity);
  if (filters.status) query.set("status", filters.status);
  if (filters.siteId) query.set("site_id", filters.siteId);
  return query;
}

export function listNotifications(
  organisationId: string,
  params: { unreadOnly?: boolean; category?: NotificationCategory; limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<NotificationListResponse> {
  const query = new URLSearchParams();
  if (params.unreadOnly) query.set("unread_only", "true");
  if (params.category) query.set("category", params.category);
  query.set("limit", String(params.limit ?? 20));
  query.set("offset", String(params.offset ?? 0));
  return request<NotificationListResponse>(
    `${organisationPath(organisationId, "notifications")}?${query.toString()}`,
    { signal },
  );
}

export function markNotificationRead(
  organisationId: string,
  notificationId: string,
  csrf: string,
): Promise<OrgNotification> {
  return request<OrgNotification>(
    organisationPath(
      organisationId,
      `notifications/${encodeURIComponent(notificationId)}/read`,
    ),
    { method: "POST", csrf },
  );
}

export function markAllNotificationsRead(
  organisationId: string,
  csrf: string,
): Promise<{ updated: number }> {
  return request<{ updated: number }>(
    organisationPath(organisationId, "notifications/read-all"),
    { method: "POST", csrf },
  );
}

export function getNotificationPreferences(
  organisationId: string,
  signal?: AbortSignal,
): Promise<NotificationPreferences> {
  return request<NotificationPreferences>(
    organisationPath(organisationId, "notifications/preferences"),
    { signal },
  );
}

export function updateNotificationPreferences(
  organisationId: string,
  prefs: {
    incidents_enabled?: boolean;
    assignments_enabled?: boolean;
    health_enabled?: boolean;
  },
  csrf: string,
): Promise<NotificationPreferences> {
  return request<NotificationPreferences>(
    organisationPath(organisationId, "notifications/preferences"),
    { method: "PUT", body: prefs, csrf },
  );
}

export function fetchReportSummary(
  organisationId: string,
  filters: ReportFilters = {},
  signal?: AbortSignal,
): Promise<ReportSummary> {
  const query = reportQuery(filters);
  const suffix = query.toString();
  return request<ReportSummary>(
    `${organisationPath(organisationId, "reports/summary")}${suffix ? `?${suffix}` : ""}`,
    { signal },
  );
}

export async function downloadIncidentsReportCsv(
  organisationId: string,
  filters: ReportFilters = {},
): Promise<Blob> {
  const query = reportQuery(filters);
  const suffix = query.toString();
  let response: Response;
  try {
    response = await fetch(
      `${organisationPath(organisationId, "reports/incidents.csv")}${suffix ? `?${suffix}` : ""}`,
      { credentials: "same-origin", cache: "no-store", headers: { Accept: "text/csv" } },
    );
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "We could not reach the service. Check your connection and try again.");
  }
  if (!response.ok) {
    let payload: ErrorPayload | null = null;
    try {
      payload = (await response.json()) as ErrorPayload;
    } catch {
      payload = null;
    }
    throw apiError(response.status, payload);
  }
  return response.blob();
}

export const NOTIFICATION_EVENT_LABELS: Record<string, string> = {
  incident_created: "Incident created",
  severity_escalated: "Severity escalated",
  incident_assigned: "Incident assigned",
  incident_acknowledged: "Incident acknowledged",
  incident_resolved: "Incident resolved",
  incident_reopened: "Incident reopened",
  incident_closed: "Incident closed",
  health_changed: "Service health changed",
};

export function notificationEventLabel(eventType: string): string {
  return NOTIFICATION_EVENT_LABELS[eventType] ?? eventType;
}

// Integrations & Automation (MVP 2D)

export type IntegrationType = "inbound_webhook" | "outbound_webhook";
export type IntegrationStatus = "enabled" | "disabled";

export type Integration = {
  id: string;
  organisation_id: string;
  name: string;
  description: string;
  type: IntegrationType;
  status: IntegrationStatus;
  config: Record<string, unknown>;
  secret_hint: string | null;
  has_secret: boolean;
  last_success_at: string | null;
  last_failure_at: string | null;
  last_error_code: string | null;
  created_at: string;
  updated_at: string;
};

export type CreatedIntegration = Integration & {
  secret: string | null;
};

export type InboundDelivery = {
  id: string;
  integration_id: string;
  provider_event_id: string;
  status: string;
  service_id: string | null;
  incident_id: string | null;
  monitoring_event_id: string | null;
  error_code: string | null;
  received_at: string;
  processed_at: string | null;
};

export type OutboundDelivery = {
  id: string;
  integration_id: string;
  event_type: string;
  dedupe_key: string;
  status: string;
  attempts: number;
  max_attempts: number;
  next_attempt_at: string;
  last_response_status: number | null;
  last_error: string | null;
  delivered_at: string | null;
  lease_expires_at?: string | null;
  created_at: string;
  updated_at: string;
};

export type ProcessDueSummary = {
  attempted: number;
  delivered: number;
  failed: number;
  dead: number;
};

export type AutomationRule = {
  id: string;
  organisation_id: string;
  name: string;
  description: string;
  trigger_event_type: string;
  conditions: Record<string, unknown>;
  action_type: string;
  action_config: Record<string, unknown>;
  status: string;
  created_at: string;
  updated_at: string;
};

export type AutomationExecution = {
  id: string;
  rule_id: string;
  trigger_event_type: string;
  trigger_ref: string;
  status: string;
  detail: string | null;
  error_code: string | null;
  incident_id: string | null;
  executed_at: string;
};

export type IntegrationsListResponse = ListResponse<Integration> & { total: number };
export type InboundDeliveriesListResponse = { items: InboundDelivery[]; total: number };
export type OutboundDeliveriesListResponse = ListResponse<OutboundDelivery> & { total: number };
export type RulesListResponse = ListResponse<AutomationRule> & { total: number };
export type ExecutionsListResponse = ListResponse<AutomationExecution> & { total: number };

export function fetchIntegrationsAccess(
  organisationId: string,
  signal?: AbortSignal,
): Promise<InventoryAccess> {
  return request<InventoryAccess>(
    organisationPath(organisationId, "integrations/access"),
    { signal },
  );
}

export function fetchAutomationsAccess(
  organisationId: string,
  signal?: AbortSignal,
): Promise<InventoryAccess> {
  return request<InventoryAccess>(
    organisationPath(organisationId, "automations/access"),
    { signal },
  );
}

export function listIntegrations(
  organisationId: string,
  params: {
    search?: string;
    status?: IntegrationStatus;
    type?: IntegrationType;
    limit?: number;
    offset?: number;
  } = {},
  signal?: AbortSignal,
): Promise<IntegrationsListResponse> {
  const query = new URLSearchParams();
  if (params.search) query.set("search", params.search);
  if (params.status) query.set("status_filter", params.status);
  if (params.type) query.set("type_filter", params.type);
  query.set("limit", String(params.limit ?? 50));
  query.set("offset", String(params.offset ?? 0));
  return request<IntegrationsListResponse>(
    `${organisationPath(organisationId, "integrations")}?${query.toString()}`,
    { signal },
  );
}

export function createIntegration(
  organisationId: string,
  input: {
    name: string;
    description?: string;
    type: IntegrationType;
    config?: Record<string, unknown>;
  },
  csrf: string,
  signal?: AbortSignal,
): Promise<CreatedIntegration> {
  return request<CreatedIntegration>(
    organisationPath(organisationId, "integrations"),
    { method: "POST", body: input, csrf, signal },
  );
}

export function getIntegration(
  organisationId: string,
  integrationId: string,
  signal?: AbortSignal,
): Promise<Integration> {
  return request<Integration>(
    organisationPath(organisationId, `integrations/${integrationId}`),
    { signal },
  );
}

export function updateIntegration(
  organisationId: string,
  integrationId: string,
  input: { name?: string; description?: string; config?: Record<string, unknown> },
  csrf: string,
  signal?: AbortSignal,
): Promise<Integration> {
  return request<Integration>(
    organisationPath(organisationId, `integrations/${integrationId}`),
    { method: "PUT", body: input, csrf, signal },
  );
}

export function enableIntegration(
  organisationId: string,
  integrationId: string,
  csrf: string,
  signal?: AbortSignal,
): Promise<Integration> {
  return request<Integration>(
    organisationPath(organisationId, `integrations/${integrationId}/enable`),
    { method: "POST", csrf, signal },
  );
}

export function disableIntegration(
  organisationId: string,
  integrationId: string,
  csrf: string,
  signal?: AbortSignal,
): Promise<Integration> {
  return request<Integration>(
    organisationPath(organisationId, `integrations/${integrationId}/disable`),
    { method: "POST", csrf, signal },
  );
}

export function rotateIntegrationSecret(
  organisationId: string,
  integrationId: string,
  csrf: string,
  signal?: AbortSignal,
): Promise<CreatedIntegration> {
  return request<CreatedIntegration>(
    organisationPath(organisationId, `integrations/${integrationId}/rotate-secret`),
    { method: "POST", csrf, signal },
  );
}

export function listInboundDeliveries(
  organisationId: string,
  params: { integrationId?: string; limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<InboundDeliveriesListResponse> {
  const query = new URLSearchParams();
  if (params.integrationId) query.set("integration_id", params.integrationId);
  query.set("limit", String(params.limit ?? 50));
  query.set("offset", String(params.offset ?? 0));
  return request<InboundDeliveriesListResponse>(
    `${organisationPath(organisationId, "integrations/deliveries/inbound")}?${query.toString()}`,
    { signal },
  );
}

export function listOutboundDeliveries(
  organisationId: string,
  params: { integrationId?: string; status?: string; limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<OutboundDeliveriesListResponse> {
  const query = new URLSearchParams();
  if (params.integrationId) query.set("integration_id", params.integrationId);
  if (params.status) query.set("status_filter", params.status);
  query.set("limit", String(params.limit ?? 50));
  query.set("offset", String(params.offset ?? 0));
  return request<OutboundDeliveriesListResponse>(
    `${organisationPath(organisationId, "integrations/deliveries/outbound")}?${query.toString()}`,
    { signal },
  );
}

export function processOutboundDeliveries(
  organisationId: string,
  csrf: string,
  signal?: AbortSignal,
): Promise<ProcessDueSummary> {
  return request<ProcessDueSummary>(
    organisationPath(organisationId, "integrations/deliveries/outbound/process"),
    { method: "POST", csrf, signal },
  );
}

export function retryOutboundDelivery(
  organisationId: string,
  deliveryId: string,
  csrf: string,
  signal?: AbortSignal,
): Promise<OutboundDelivery> {
  return request<OutboundDelivery>(
    organisationPath(organisationId, `integrations/deliveries/outbound/${deliveryId}/retry`),
    { method: "POST", csrf, signal },
  );
}

export function listAutomationRules(
  organisationId: string,
  params: { limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<RulesListResponse> {
  const query = new URLSearchParams();
  query.set("limit", String(params.limit ?? 50));
  query.set("offset", String(params.offset ?? 0));
  return request<RulesListResponse>(
    `${organisationPath(organisationId, "automations")}?${query.toString()}`,
    { signal },
  );
}

export function createAutomationRule(
  organisationId: string,
  input: {
    name: string;
    description?: string;
    trigger_event_type: string;
    conditions?: Record<string, unknown>;
    action_type: string;
    action_config?: Record<string, unknown>;
  },
  csrf: string,
  signal?: AbortSignal,
): Promise<AutomationRule> {
  return request<AutomationRule>(
    organisationPath(organisationId, "automations"),
    { method: "POST", body: input, csrf, signal },
  );
}

export function updateAutomationRule(
  organisationId: string,
  ruleId: string,
  input: {
    name?: string;
    description?: string;
    trigger_event_type?: string;
    conditions?: Record<string, unknown>;
    action_type?: string;
    action_config?: Record<string, unknown>;
  },
  csrf: string,
  signal?: AbortSignal,
): Promise<AutomationRule> {
  return request<AutomationRule>(
    organisationPath(organisationId, `automations/${ruleId}`),
    { method: "PUT", body: input, csrf, signal },
  );
}

export function enableAutomationRule(
  organisationId: string,
  ruleId: string,
  csrf: string,
  signal?: AbortSignal,
): Promise<AutomationRule> {
  return request<AutomationRule>(
    organisationPath(organisationId, `automations/${ruleId}/enable`),
    { method: "POST", csrf, signal },
  );
}

export function disableAutomationRule(
  organisationId: string,
  ruleId: string,
  csrf: string,
  signal?: AbortSignal,
): Promise<AutomationRule> {
  return request<AutomationRule>(
    organisationPath(organisationId, `automations/${ruleId}/disable`),
    { method: "POST", csrf, signal },
  );
}

export function listRuleExecutions(
  organisationId: string,
  ruleId: string,
  params: { limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<ExecutionsListResponse> {
  const query = new URLSearchParams();
  query.set("limit", String(params.limit ?? 50));
  query.set("offset", String(params.offset ?? 0));
  return request<ExecutionsListResponse>(
    `${organisationPath(organisationId, `automations/${ruleId}/executions`)}?${query.toString()}`,
    { signal },
  );
}

export function listAllAutomationExecutions(
  organisationId: string,
  params: { limit?: number; offset?: number } = {},
  signal?: AbortSignal,
): Promise<ExecutionsListResponse> {
  const query = new URLSearchParams();
  query.set("limit", String(params.limit ?? 50));
  query.set("offset", String(params.offset ?? 0));
  return request<ExecutionsListResponse>(
    `${organisationPath(organisationId, "automations/executions")}?${query.toString()}`,
    { signal },
  );
}
