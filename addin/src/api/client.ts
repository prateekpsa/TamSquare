// Bearer-token client for {API_BASE}/api/v1.
//
// Sends `Authorization: Bearer <access>` on every call, refreshes once on a 401 and retries, and
// turns error envelopes into ApiError. If the refresh fails the session is cleared, so the task
// pane falls back to the sign-in screen.

import { API_ROOT } from "../config";
import { getAccessToken, refreshSession, signOut } from "../auth/session";
import { ApiError, networkError, notSignedInError, parseResponse } from "./errors";

export { ApiError } from "./errors";

export interface RequestOptions {
  body?: unknown;
  headers?: Record<string, string>;
  query?: Record<string, string | number | undefined>;
}

function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const url = `${API_ROOT}${path}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

async function send(method: string, url: string, token: string, options: RequestOptions): Promise<Response> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    Authorization: `Bearer ${token}`,
    ...options.headers,
  };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  try {
    return await fetch(url, {
      method,
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      // Bearer only: no ambient credentials (security.md §4.3, §4.4).
      credentials: "omit",
      cache: "no-store",
    });
  } catch {
    throw networkError();
  }
}

export async function apiRequest<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
  const token = getAccessToken();
  if (!token) throw notSignedInError();
  const url = buildUrl(path, options.query);

  let response = await send(method, url, token, options);
  if (response.status === 401) {
    // Another call may already have refreshed; only refresh if the token is unchanged.
    let next = getAccessToken();
    if (next === token) {
      const refreshed = await refreshSession();
      next = refreshed ? getAccessToken() : null;
    }
    if (!next) throw notSignedInError();
    response = await send(method, url, next, options);
    if (response.status === 401) {
      signOut();
      throw notSignedInError();
    }
  }
  return parseResponse<T>(response);
}

export const api = {
  get: <T>(path: string, options?: RequestOptions) => apiRequest<T>("GET", path, options),
  post: <T>(path: string, body?: unknown, options?: RequestOptions) =>
    apiRequest<T>("POST", path, { ...options, body }),
};

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}
