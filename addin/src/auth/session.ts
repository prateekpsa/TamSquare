// In-memory session for the add-in (ADR AD-13, security.md §4.3).
//
// The bearer token lives only in this module's closure. It is never written to localStorage,
// sessionStorage, Office settings, OfficeRuntime.storage or cookies; closing the workbook or
// reloading the runtime signs the user out. Because the add-in uses a shared runtime, the custom
// functions and the task pane import this same module instance and so share the token.

import { API_ROOT } from "../config";
import { ApiError, networkError, parseResponse } from "../api/errors";
import type { AddinUser, TokenResponse } from "../api/types";

interface SessionState {
  access: string;
  refresh: string;
  expiresAt: number;
  user: AddinUser;
}

type Listener = (user: AddinUser | null) => void;

let state: SessionState | null = null;
let refreshInFlight: Promise<boolean> | null = null;
const listeners = new Set<Listener>();

function notify(): void {
  const user = state?.user ?? null;
  for (const listener of Array.from(listeners)) {
    try {
      listener(user);
    } catch {
      // A failing listener must not break the others.
    }
  }
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_ROOT}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body),
      credentials: "omit",
      cache: "no-store",
    });
  } catch {
    throw networkError();
  }
  return parseResponse<T>(response);
}

function isTokenResponse(value: unknown): value is TokenResponse {
  if (typeof value !== "object" || value === null) return false;
  const v = value as Record<string, unknown>;
  return typeof v.access === "string" && typeof v.refresh === "string" && typeof v.expires_in === "number";
}

/** Signs in with email and password; 401 becomes an `invalid_credentials` ApiError. */
export async function signIn(email: string, password: string): Promise<AddinUser> {
  let data: unknown;
  try {
    data = await postJson<unknown>("/auth/addin/token", { email, password });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      throw new ApiError(401, "invalid_credentials", "Email or password is incorrect.", undefined, error.requestId);
    }
    throw error;
  }
  if (!isTokenResponse(data) || !data.user) {
    throw new ApiError(500, "invalid_response", "The sign-in response was not understood.");
  }
  state = {
    access: data.access,
    refresh: data.refresh,
    expiresAt: Date.now() + data.expires_in * 1000,
    user: data.user,
  };
  notify();
  return data.user;
}

/**
 * Exchanges the refresh token for a new pair. Concurrent callers share one request.
 * Returns false (and signs out) when the refresh is rejected.
 */
export function refreshSession(): Promise<boolean> {
  if (refreshInFlight) return refreshInFlight;
  const current = state;
  if (!current) return Promise.resolve(false);

  refreshInFlight = (async () => {
    try {
      const data = await postJson<unknown>("/auth/addin/refresh", { refresh: current.refresh });
      if (!isTokenResponse(data)) throw new ApiError(500, "invalid_response", "Bad refresh response.");
      // Ignore the result if the user signed out (or in as someone else) meanwhile.
      if (state !== current) return state !== null;
      state = {
        access: data.access,
        refresh: data.refresh,
        expiresAt: Date.now() + data.expires_in * 1000,
        user: current.user,
      };
      return true;
    } catch (error) {
      // A network failure keeps the session (the user may be offline); a rejection ends it.
      if (error instanceof ApiError && error.code === "network_error") throw error;
      if (state === current) signOut();
      return false;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

/** Clears the in-memory session. The backend contract has no revoke endpoint yet. */
export function signOut(): void {
  const hadSession = state !== null;
  state = null;
  if (hadSession) notify();
}

export function getAccessToken(): string | null {
  return state?.access ?? null;
}

export function getUser(): AddinUser | null {
  return state?.user ?? null;
}

export function isSignedIn(): boolean {
  return state !== null;
}

/** Milliseconds since epoch when the access token expires, or null when signed out. */
export function getExpiresAt(): number | null {
  return state?.expiresAt ?? null;
}

export function subscribe(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/**
 * Resolves true when a user is signed in (at once if one already is), or false if the signal
 * aborts first.
 */
export function waitForSignIn(signal?: AbortSignal): Promise<boolean> {
  if (state) return Promise.resolve(true);
  if (signal?.aborted) return Promise.resolve(false);
  return new Promise((resolve) => {
    const onAbort = () => {
      unsubscribe();
      resolve(false);
    };
    const unsubscribe = subscribe((user) => {
      if (user) {
        unsubscribe();
        signal?.removeEventListener("abort", onAbort);
        resolve(true);
      }
    });
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}
