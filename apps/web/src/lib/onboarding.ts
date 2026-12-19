import { ApiError, type ApiFieldErrors } from "@/lib/inventory";

export type OnboardingStepStatus = "complete" | "pending" | "blocked";

export type OnboardingState =
  | "not_started"
  | "in_progress"
  | "ready"
  | "complete"
  | "needs_attention";

export type OnboardingStep = {
  key: string;
  title: string;
  description: string;
  required: boolean;
  status: OnboardingStepStatus;
  detail: string | null;
  blocked_reason: string | null;
  action_label: string | null;
  action_path: string | null;
  can_action: boolean;
};

export type OnboardingResponse = {
  organisation_id: string;
  name: string;
  slug: string;
  status: string;
  role: string;
  permissions: string[];
  state: OnboardingState;
  completed_at: string | null;
  completed_by_name: string | null;
  completion_stale: boolean;
  ready: boolean;
  required_complete: number;
  required_total: number;
  recommended_complete: number;
  recommended_total: number;
  steps: OnboardingStep[];
};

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

  let payload: { detail?: unknown } | null = null;
  try {
    payload = (await response.json()) as { detail?: unknown };
  } catch {
    payload = null;
  }

  if (!response.ok) throw apiError(response.status, payload);
  return payload as T;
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

function messageForCode(code: string): string {
  const CODE_MESSAGES: Record<string, string> = {
    NOT_FOUND: "This record no longer exists.",
    DUPLICATE_NAME: "A record with this name already exists.",
    CSRF_REJECTED:
      "Your security token is no longer valid. Refresh the page and try again.",
    SERVICE_UNAVAILABLE: "The service is temporarily unavailable. Try again shortly.",
    TENANT_UNAVAILABLE:
      "The organisation service is temporarily unavailable. Try again shortly.",
    FORBIDDEN: "You do not have permission to do that.",
    ONBOARDING_NOT_READY: "Required steps are not complete.",
  };
  return CODE_MESSAGES[code] ?? "The request could not be completed. Try again.";
}

function validationErrors(detail: unknown): { fields: ApiFieldErrors; message: string } {
  const fields: ApiFieldErrors = {};
  const messages: string[] = [];
  if (Array.isArray(detail)) {
    for (const item of detail as { loc?: unknown; msg?: unknown }[]) {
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

function apiError(status: number, payload: { detail?: unknown } | null): ApiError {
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

export async function fetchOnboarding(
  organisationId: string,
  signal?: AbortSignal,
): Promise<OnboardingResponse> {
  return request<OnboardingResponse>(
    `/api/v1/organisations/${encodeURIComponent(organisationId)}/onboarding`,
    { signal },
  );
}

export async function completeOnboarding(
  organisationId: string,
  csrf: string,
): Promise<OnboardingResponse> {
  return request<OnboardingResponse>(
    `/api/v1/organisations/${encodeURIComponent(organisationId)}/onboarding/complete`,
    { method: "POST", csrf },
  );
}

export async function reopenOnboarding(
  organisationId: string,
  csrf: string,
): Promise<OnboardingResponse> {
  return request<OnboardingResponse>(
    `/api/v1/organisations/${encodeURIComponent(organisationId)}/onboarding/reopen`,
    { method: "POST", csrf },
  );
}
