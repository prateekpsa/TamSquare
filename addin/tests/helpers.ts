import { vi } from "vitest";
import { signIn } from "../src/auth/session";

export const API = "http://127.0.0.1:8000/api/v1";
export const ESTIMATE_ID = "4c1d2f6e-1111-4222-8333-944455556666";

export const USER = {
  id: "1b5c0000-0000-4000-8000-000000000001",
  email: "analyst@example.com",
  display_name: "Analyst",
  roles: ["analyst"],
  permissions: ["estimates.create"],
};

export interface Call {
  method: string;
  url: string;
  path: string;
  headers: Record<string, string>;
  body: unknown;
}

export type Handler = (call: Call) => Response | Promise<Response>;

export function json(status: number, body: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

export function errorEnvelope(status: number, code: string, message = code): Response {
  return json(status, { error: { code, message, details: null, request_id: "req-1" } });
}

/** Installs a fetch mock that records calls and routes them to `handler`. */
export function mockFetch(handler: Handler) {
  const calls: Call[] = [];
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const headers: Record<string, string> = {};
    for (const [k, v] of Object.entries((init?.headers as Record<string, string>) ?? {})) headers[k.toLowerCase()] = v;
    const call: Call = {
      method: init?.method ?? "GET",
      url,
      path: url.startsWith(API) ? url.slice(API.length) : url,
      headers,
      body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined,
    };
    calls.push(call);
    return handler(call);
  });
  vi.stubGlobal("fetch", fn);
  return { calls, fn };
}

export function tokenResponse(access = "access-1", refresh = "refresh-1", withUser = true) {
  return { access, refresh, expires_in: 900, ...(withUser ? { user: USER } : {}) };
}

/** Signs in through a one-off fetch mock; tests install their own mock afterwards. */
export async function signInAs(access = "access-1", refresh = "refresh-1") {
  mockFetch(() => json(200, tokenResponse(access, refresh)));
  await signIn(USER.email, "correct horse");
}

export function summary(status: string, results: unknown[] = [], id = ESTIMATE_ID) {
  return { id, status, results };
}

export const TAM_RESULT = {
  measure: "TAM",
  range: { low: "318000000.000000", base: "412000000.000000", high: "530000000.000000" },
  currency: "USD",
  grade: "B",
};

export const SAM_RESULT = {
  measure: "SAM",
  range: { low: "100000000.500000", base: "120000000.000000", high: "150000000.000000" },
  currency: "USD",
  grade: "B",
};

/** A StreamingInvocation stand-in that records every value set on the cell. */
export function fakeInvocation(address = "Sheet1!B2") {
  const values: unknown[] = [];
  const invocation = {
    address,
    functionName: "ESTIMATE",
    parameterAddresses: [],
    onCanceled: undefined as undefined | (() => void),
    setResult: (value: unknown) => {
      values.push(value);
    },
  };
  return { invocation, values };
}

/** A promise that is settled by the test, to hold a request in flight. */
export function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}
