import { createRequire } from "node:module";
import { describe, expect, it } from "vitest";

// csp.js is CommonJS because webpack.config.js requires it.
const require = createRequire(import.meta.url);
const csp = require("../csp.js") as {
  OFFICE_JS_HOST: string;
  OFFICE_FRAME_ANCESTORS: string[];
  buildMetaCsp: (apiOrigin: string, dev: boolean) => string;
  buildHeaderCsp: (apiOrigin: string, dev: boolean) => string;
  buildHostHeaders: (apiOrigin: string, dev: boolean) => Record<string, string>;
};

const API = "https://api.example.test";

function directive(policy: string, name: string): string[] {
  const found = policy
    .split(";")
    .map((part) => part.trim())
    .find((part) => part === name || part.startsWith(`${name} `));
  return found ? found.split(/\s+/).slice(1) : [];
}

describe("add-in host CSP", () => {
  it("allows scripts only from self and the Office.js host", () => {
    const sources = directive(csp.buildMetaCsp(API, false), "script-src");
    expect(sources).toEqual(["'self'", csp.OFFICE_JS_HOST]);
  });

  it("allows connections to self, the API origin and the Office.js host only", () => {
    const sources = directive(csp.buildMetaCsp(API, false), "connect-src");
    expect(sources).toEqual(["'self'", API, csp.OFFICE_JS_HOST]);
  });

  it("allows the dev-server websocket only in dev mode", () => {
    expect(directive(csp.buildMetaCsp(API, true), "connect-src")).toContain("wss://localhost:3000");
    expect(directive(csp.buildMetaCsp(API, false), "connect-src")).not.toContain("wss://localhost:3000");
  });

  it("blocks plugins, inline styles and remote images", () => {
    const policy = csp.buildMetaCsp(API, false);
    expect(directive(policy, "object-src")).toEqual(["'none'"]);
    expect(directive(policy, "style-src")).toEqual(["'self'"]);
    expect(directive(policy, "img-src")).toEqual(["'self'", "data:"]);
    expect(policy).not.toContain("unsafe-inline");
    expect(policy).not.toContain("unsafe-eval");
  });

  it("keeps frame-ancestors out of the meta policy, where browsers ignore it", () => {
    expect(csp.buildMetaCsp(API, false)).not.toContain("frame-ancestors");
  });

  it("puts frame-ancestors in the header policy, limited to named Office hosts", () => {
    const ancestors = directive(csp.buildHeaderCsp(API, false), "frame-ancestors");
    expect(ancestors).toEqual(csp.OFFICE_FRAME_ANCESTORS);
    expect(ancestors).not.toContain("*");
    expect(ancestors.every((source) => source.startsWith("https://"))).toBe(true);
  });

  it("sends the full header set from the dev server", () => {
    const headers = csp.buildHostHeaders(API, true);
    expect(headers["Content-Security-Policy"]).toBe(csp.buildHeaderCsp(API, true));
    expect(headers["X-Content-Type-Options"]).toBe("nosniff");
    expect(headers["Referrer-Policy"]).toBeTruthy();
    expect(headers["Permissions-Policy"]).toBeTruthy();
    // frame-ancestors replaces X-Frame-Options, which cannot allow Office hosts selectively.
    expect(headers).not.toHaveProperty("X-Frame-Options");
  });
});
