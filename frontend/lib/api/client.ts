function resolveApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  const isHostedProduction =
    process.env.VERCEL_ENV === "production" || process.env.NEXT_PUBLIC_APP_ENV === "production";

  if (isHostedProduction) {
    if (!configured) {
      throw new Error("NEXT_PUBLIC_API_BASE_URL must be configured in production.");
    }
    const parsed = new URL(configured);
    const host = parsed.hostname.toLowerCase();
    if (parsed.protocol !== "https:" || host === "localhost" || host === "127.0.0.1" || host === "0.0.0.0") {
      throw new Error(`Invalid production NEXT_PUBLIC_API_BASE_URL: ${configured}`);
    }
    return configured.replace(/\/+$/, "");
  }

  return (configured || "http://localhost:8000").replace(/\/+$/, "");
}

export const API_BASE_URL = resolveApiBaseUrl();
export const API_V1_BASE = `${API_BASE_URL}/api/v1`;

const TOKEN_STORAGE_KEY = "rag_notebook_token";

export class ApiError extends Error {
  status: number;
  detail: string;
  requestId: string | null;
  retryAfterSeconds: number | null;

  constructor(
    status: number,
    detail: string,
    requestId: string | null = null,
    retryAfterSeconds: number | null = null,
  ) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.requestId = requestId;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

let authExpiredHandler: (() => void) | null = null;

export function setAuthExpiredHandler(handler: (() => void) | null): void {
  authExpiredHandler = handler;
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } catch {
    // Ignore storage errors in restricted environments.
  }
}

export function clearStoredToken(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage errors in restricted environments.
  }
}

interface ValidationIssue {
  loc?: Array<string | number>;
  msg?: string;
}

function parseErrorDetail(body: unknown, fallback: string): string {
  if (!body || typeof body !== "object") return fallback;
  const record = body as Record<string, unknown>;
  const detail = record.detail;

  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }

  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as ValidationIssue;
    if (first && typeof first.msg === "string") {
      const field = Array.isArray(first.loc) ? first.loc[first.loc.length - 1] : undefined;
      return field && field !== "body" ? `${String(field)}: ${first.msg}` : first.msg;
    }
  }

  return fallback;
}

export interface ApiRequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  auth?: boolean;
}

export async function apiRequest<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const { body, auth = true, headers: customHeaders, ...rest } = options;

  const headers = new Headers(customHeaders);
  const isFormData = typeof FormData !== "undefined" && body instanceof FormData;

  if (!isFormData && body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  if (auth) {
    const token = getStoredToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }

  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const response = await fetch(`${API_V1_BASE}${normalizedPath}`, {
    ...rest,
    headers,
    body:
      body === undefined
        ? undefined
        : isFormData
          ? (body as FormData)
          : JSON.stringify(body),
  });

  const requestId = response.headers.get("X-Request-ID");
  const retryAfterRaw = response.headers.get("Retry-After");
  const retryAfterSeconds =
    retryAfterRaw && /^\d+$/.test(retryAfterRaw.trim()) ? Number.parseInt(retryAfterRaw, 10) : null;

  if (!response.ok) {
    let parsedBody: unknown = null;
    try {
      const contentType = response.headers.get("Content-Type") ?? "";
      if (contentType.includes("application/json")) {
        parsedBody = await response.json();
      }
    } catch {
      parsedBody = null;
    }

    const detail = parseErrorDetail(parsedBody, response.statusText || `Request failed (${response.status})`);

    // Only clear session on authentication failures (401) or inactive-user 403.
    // Other 403 responses are authorization failures and must keep the session intact.
    if (auth && (response.status === 401 || (response.status === 403 && detail === "Inactive user"))) {
      clearStoredToken();
      authExpiredHandler?.();
    }

    throw new ApiError(response.status, detail, requestId, retryAfterSeconds);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}
