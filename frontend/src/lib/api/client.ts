/** Browser client for the API. The access token lives in memory only; the refresh token is an httpOnly cookie. */

import type { SessionOut } from "./schema";

const BASE = "/api/v1";

let accessToken: string | null = null;
let organizationId: string | null = null;
let refreshing: Promise<SessionOut | null> | null = null;
let onSignedOut: () => void = () => undefined;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: unknown = null,
  ) {
    super(message);
  }

  /** Field errors from validation, by dotted path without the "body." prefix. */
  get fields(): Record<string, string> {
    if (this.status !== 422 || !Array.isArray(this.details)) return {};
    return Object.fromEntries(
      this.details
        .filter((item): item is { field: string; message: string } => typeof item?.field === "string")
        .map((item) => [item.field.replace(/^body\./, ""), item.message]),
    );
  }
}

export type Params = Record<string, string | number | boolean | null | undefined | string[]>;

export function buildQuery(params: Params = {}): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    for (const item of Array.isArray(value) ? value : [value]) query.append(key, String(item));
  }
  const text = query.toString();
  return text ? `?${text}` : "";
}

export function setAccessToken(token: string | null) {
  accessToken = token;
}

export function setOrganization(id: string | null) {
  organizationId = id;
}

export function setSignedOutHandler(handler: () => void) {
  onSignedOut = handler;
}

async function toError(response: Response): Promise<ApiError> {
  try {
    const { error } = await response.json();
    return new ApiError(response.status, error.code, error.message, error.details);
  } catch {
    const message =
      response.status >= 500 ? "The API is not responding. Try again shortly." : response.statusText;
    return new ApiError(response.status, "unknown", message);
  }
}

/** Exchanges the refresh cookie for a new session. Concurrent callers share one request. */
export function refreshSession(): Promise<SessionOut | null> {
  refreshing ??= fetch(`${BASE}/auth/refresh`, { method: "POST" })
    .then(async (response) => {
      if (response.status === 401) return null;
      if (!response.ok) throw await toError(response);
      const session = (await response.json()) as SessionOut;
      setAccessToken(session.access_token);
      return session;
    })
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

async function send(
  method: string,
  path: string,
  init: { body?: unknown; params?: Params; headers?: HeadersInit },
) {
  const headers = new Headers(init.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  if (organizationId) headers.set("X-Organization-Id", organizationId);
  let body: BodyInit | undefined;
  if (init.body instanceof FormData) body = init.body;
  else if (init.body !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(init.body);
  }
  return fetch(`${BASE}${path}${buildQuery(init.params)}`, { method, headers, body });
}

async function request(
  method: string,
  path: string,
  init: Parameters<typeof send>[2] = {},
): Promise<Response> {
  let response: Response;
  try {
    response = await send(method, path, init);
    const signingIn = /^\/auth\/(login|register|demo|refresh|password)$/.test(path);
    if (response.status === 401 && !signingIn) {
      if (await refreshSession()) response = await send(method, path, init);
      if (response.status === 401) {
        setAccessToken(null);
        onSignedOut();
      }
    }
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(0, "network", "Could not reach the server. Check your connection and try again.");
  }
  if (!response.ok) throw await toError(response);
  return response;
}

async function json<T>(...args: Parameters<typeof request>): Promise<T> {
  return (await (await request(...args)).json()) as T;
}

export const api = {
  get: <T>(path: string, params?: Params) => json<T>("GET", path, { params }),
  post: <T>(path: string, body?: unknown, params?: Params) => json<T>("POST", path, { body, params }),
  put: <T>(path: string, body: unknown) => json<T>("PUT", path, { body }),
  patch: <T>(path: string, body: unknown) => json<T>("PATCH", path, { body }),
  delete: <T>(path: string, params?: Params) => json<T>("DELETE", path, { params }),

  /** Downloads a file through an authenticated request. */
  async download(path: string, params: Params, fallbackName: string) {
    const response = await request("GET", path, { params });
    const name =
      /filename="([^"]+)"/.exec(response.headers.get("content-disposition") ?? "")?.[1] ?? fallbackName;
    const url = URL.createObjectURL(await response.blob());
    const link = Object.assign(document.createElement("a"), { href: url, download: name });
    link.click();
    URL.revokeObjectURL(url);
  },
};
