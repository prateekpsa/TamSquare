import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiRequest } from "../src/api/client";
import { ApiError } from "../src/api/errors";
import {
  getAccessToken,
  getUser,
  isSignedIn,
  refreshSession,
  signIn,
  signOut,
  subscribe,
} from "../src/auth/session";
import { USER, errorEnvelope, json, mockFetch, tokenResponse } from "./helpers";

/** A storage object whose every touch is recorded in `touched`. */
function spyStorage(name: string, touched: string[]) {
  return new Proxy(
    {},
    {
      get(_t, prop) {
        touched.push(`${name}.get:${String(prop)}`);
        return () => undefined;
      },
      set(_t, prop) {
        touched.push(`${name}.set:${String(prop)}`);
        return true;
      },
    },
  );
}

describe("in-memory token store", () => {
  const touched: string[] = [];

  beforeEach(() => {
    signOut();
    touched.length = 0;
    vi.stubGlobal("localStorage", spyStorage("localStorage", touched));
    vi.stubGlobal("sessionStorage", spyStorage("sessionStorage", touched));
    vi.stubGlobal("indexedDB", spyStorage("indexedDB", touched));
    vi.stubGlobal("OfficeRuntime", { storage: spyStorage("OfficeRuntime.storage", touched) });
    vi.stubGlobal("Office", { context: { document: { settings: spyStorage("Office.settings", touched) } } });
    vi.stubGlobal("document", {
      get cookie() {
        touched.push("cookie:get");
        return "";
      },
      set cookie(_v: string) {
        touched.push("cookie:set");
      },
    });
  });

  afterEach(() => {
    signOut();
    vi.unstubAllGlobals();
  });

  it("signs in, refreshes, calls the API and signs out without touching any storage", async () => {
    const { calls } = mockFetch((call) => {
      if (call.path === "/auth/addin/token") return json(200, tokenResponse("a1", "r1"));
      if (call.path === "/auth/addin/refresh") return json(200, tokenResponse("a2", "r2", false));
      return json(200, { ok: true });
    });

    const user = await signIn(USER.email, "pw");
    expect(user).toEqual(USER);
    expect(getUser()).toEqual(USER);
    expect(getAccessToken()).toBe("a1");
    expect(await refreshSession()).toBe(true);
    expect(getAccessToken()).toBe("a2");
    await apiRequest("GET", "/estimates");
    expect(calls.at(-1)?.headers.authorization).toBe("Bearer a2");
    signOut();

    expect(isSignedIn()).toBe(false);
    expect(getAccessToken()).toBeNull();
    expect(touched).toEqual([]);
    // No ambient credentials are sent.
    for (const call of calls) expect(call.headers.cookie).toBeUndefined();
    expect(vi.mocked(fetch).mock.calls.every(([, init]) => init?.credentials === "omit")).toBe(true);
  });

  it("source code never references persistent storage", () => {
    const root = join(__dirname, "..", "src");
    const files: string[] = [];
    const walk = (dir: string) => {
      for (const name of readdirSync(dir)) {
        const full = join(dir, name);
        if (statSync(full).isDirectory()) walk(full);
        else if (/\.(ts|tsx)$/.test(name)) files.push(full);
      }
    };
    walk(root);
    expect(files.length).toBeGreaterThan(5);
    const forbidden = /localStorage|sessionStorage|indexedDB|document\.cookie|\.settings\.set|OfficeRuntime\.storage/;
    const offenders = files.filter((f) => forbidden.test(readFileSync(f, "utf8").replace(/\/\/.*$/gm, "")));
    expect(offenders).toEqual([]);
  });

  it("maps a 401 on sign-in to invalid_credentials and stays signed out", async () => {
    mockFetch(() => errorEnvelope(401, "not_authenticated", "Bad credentials."));
    await expect(signIn(USER.email, "wrong")).rejects.toMatchObject({ code: "invalid_credentials", status: 401 });
    expect(isSignedIn()).toBe(false);
  });

  it("notifies subscribers on sign-in and sign-out", async () => {
    mockFetch(() => json(200, tokenResponse()));
    const seen: Array<string | null> = [];
    const off = subscribe((u) => seen.push(u?.email ?? null));
    await signIn(USER.email, "pw");
    signOut();
    off();
    expect(seen).toEqual([USER.email, null]);
  });
});

describe("API client", () => {
  afterEach(() => {
    signOut();
    vi.unstubAllGlobals();
  });

  it("refuses to call without a session", async () => {
    const { calls } = mockFetch(() => json(200, {}));
    await expect(apiRequest("GET", "/estimates")).rejects.toMatchObject({ code: "not_authenticated" });
    expect(calls).toHaveLength(0);
  });

  it("refreshes once on 401, retries, and shares one refresh between concurrent calls", async () => {
    mockFetch(() => json(200, tokenResponse("a1", "r1")));
    await signIn(USER.email, "pw");
    const { calls } = mockFetch((call) => {
      if (call.path === "/auth/addin/refresh") return json(200, tokenResponse("a2", "r2", false));
      return call.headers.authorization === "Bearer a2" ? json(200, { ok: true }) : errorEnvelope(401, "not_authenticated");
    });

    const results = await Promise.all([apiRequest("GET", "/a"), apiRequest("GET", "/b")]);
    expect(results).toEqual([{ ok: true }, { ok: true }]);
    expect(calls.filter((c) => c.path === "/auth/addin/refresh")).toHaveLength(1);
  });

  it("signs out when the retried call is still 401", async () => {
    mockFetch(() => json(200, tokenResponse("a1", "r1")));
    await signIn(USER.email, "pw");
    mockFetch((call) =>
      call.path === "/auth/addin/refresh"
        ? json(200, tokenResponse("a2", "r2", false))
        : errorEnvelope(401, "not_authenticated"),
    );
    await expect(apiRequest("GET", "/x")).rejects.toMatchObject({ code: "not_authenticated" });
    expect(isSignedIn()).toBe(false);
  });

  it("parses the error envelope", async () => {
    mockFetch(() => json(200, tokenResponse()));
    await signIn(USER.email, "pw");
    mockFetch(() => errorEnvelope(429, "rate_limited", "Slow down."));
    const error = await apiRequest("GET", "/x").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 429, code: "rate_limited", message: "Slow down.", requestId: "req-1" });
  });

  it("reports network failures as network_error", async () => {
    mockFetch(() => json(200, tokenResponse()));
    await signIn(USER.email, "pw");
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    await expect(apiRequest("GET", "/x")).rejects.toMatchObject({ code: "network_error" });
    expect(isSignedIn()).toBe(true);
  });
});
