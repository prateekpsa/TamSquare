import { ApiError } from "../api/errors";

/**
 * Text for an alert. The API message is written for people; the error code is not, so it stays out
 * of the visible text (it is still on the ApiError for logs and support).
 */
export function describeError(error: unknown, fallback: string): string {
  return error instanceof ApiError && error.message ? error.message : fallback;
}
