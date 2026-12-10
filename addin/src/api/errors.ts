import type { ErrorEnvelope } from "./types";

/** An API failure carrying the error envelope's code (docs/api_contracts.md §1.2). */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;
  readonly requestId: string | undefined;

  constructor(status: number, code: string, message: string, details?: unknown, requestId?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

const FALLBACK_CODES: Record<number, string> = {
  400: "validation_error",
  401: "not_authenticated",
  403: "permission_denied",
  404: "not_found",
  409: "invalid_state",
  412: "version_mismatch",
  413: "payload_too_large",
  422: "unprocessable_question",
  429: "rate_limited",
  500: "internal_error",
  503: "dependency_unavailable",
};

function isErrorEnvelope(value: unknown): value is ErrorEnvelope {
  if (typeof value !== "object" || value === null) return false;
  const error = (value as { error?: unknown }).error;
  return (
    typeof error === "object" &&
    error !== null &&
    typeof (error as { code?: unknown }).code === "string" &&
    typeof (error as { message?: unknown }).message === "string"
  );
}

async function readJson(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return undefined;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return undefined;
  }
}

/** Parses a fetch Response: JSON body on 2xx, ApiError (from the envelope when present) otherwise. */
export async function parseResponse<T>(response: Response): Promise<T> {
  const body = await readJson(response);
  if (response.ok) return body as T;

  const requestId = response.headers.get("X-Request-ID") ?? undefined;
  if (isErrorEnvelope(body)) {
    const { code, message, details, request_id } = body.error;
    throw new ApiError(response.status, code, message, details, request_id ?? requestId);
  }
  const code = FALLBACK_CODES[response.status] ?? (response.status >= 500 ? "internal_error" : "http_error");
  throw new ApiError(response.status, code, `Request failed with HTTP ${response.status}.`, undefined, requestId);
}

export function networkError(): ApiError {
  return new ApiError(0, "network_error", "Cannot reach the TamSquare API. Check your connection.");
}

export function notSignedInError(): ApiError {
  return new ApiError(401, "not_authenticated", "Sign in via the TamSquare pane.");
}
