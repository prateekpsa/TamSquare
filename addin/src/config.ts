// Build-time configuration. webpack's DefinePlugin replaces these globals; tests and other
// non-webpack runs fall back to the local development defaults.
declare const __API_BASE__: string | undefined;
declare const __WEB_APP_BASE__: string | undefined;

function stripTrailingSlash(value: string): string {
  return value.replace(/\/+$/, "");
}

export const API_BASE = stripTrailingSlash(
  typeof __API_BASE__ === "string" && __API_BASE__ ? __API_BASE__ : "http://127.0.0.1:8000",
);

export const API_ROOT = `${API_BASE}/api/v1`;

export const WEB_APP_BASE = stripTrailingSlash(
  typeof __WEB_APP_BASE__ === "string" && __WEB_APP_BASE__ ? __WEB_APP_BASE__ : "http://localhost:5173",
);

export function webAppEstimateUrl(estimateId: string): string {
  return `${WEB_APP_BASE}/estimates/${encodeURIComponent(estimateId)}`;
}

/** Interval between GET /estimates/{id}/summary polls in TAM.ESTIMATE. */
export const POLL_INTERVAL_MS = 5000;
