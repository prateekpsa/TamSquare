// Custom functions TAM.ESTIMATE, TAM.RANGE and TAM.SOURCE (docs/api_contracts.md §12).
//
// The JSDoc tags below are read by custom-functions-metadata-plugin to generate functions.json.
// Numbers arrive as decimal strings; they are converted with Number() only to hand Excel a numeric
// cell value. No arithmetic is done on them here.

import { ApiError } from "../api/errors";
import { createEstimate, getEstimateSources, getEstimateSummary } from "../api/estimates";
import type { EstimateSummary, Measure } from "../api/types";
import { isSignedIn, signOut, waitForSignIn } from "../auth/session";
import { POLL_INTERVAL_MS } from "../config";
import { showTaskpane } from "../office/host";
import {
  clearAwaiting,
  getEstimateForKey,
  markAwaiting,
  rememberEstimate,
} from "../shared/estimateRegistry";
import { deriveIdempotencyKey, normalizeQuestion } from "./idempotency";

export const SIGN_IN_MESSAGE = "Sign in via the TamSquare pane";
export const CALCULATING_MESSAGE = "Calculating…";
export const CONFIRM_MESSAGE = "Confirm codes in the TamSquare pane";
export const SOURCE_HEADER = ["Label", "Value", "Tier", "URL"];

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const MEASURES: Measure[] = ["TAM", "SAM", "SOM"];
const TRANSIENT_CODES = new Set(["network_error", "dependency_unavailable", "rate_limited"]);

const STATUS_LABELS: Record<string, string> = {
  queued: "queued",
  parsing: "parsing question",
  running: "running",
};

type CellValue = string | number;

export function errorText(code: string, message?: string): string {
  return message ? `#ERROR ${code}: ${message}` : `#ERROR ${code}`;
}

function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  return new ApiError(0, "internal_error", "Unexpected error in the add-in.");
}

/** Decimal string → Excel number. Returns null if the string is not a finite number. */
export function toExcelNumber(value: string | null | undefined): number | null {
  if (value === null || value === undefined || String(value).trim() === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

function isBlank(value: unknown): boolean {
  return value === null || value === undefined || (typeof value === "string" && value.trim() === "");
}

/**
 * Builds the question text sent to POST /estimates. The contract has no geography/year fields,
 * so optional arguments are appended to the question for the parser to read.
 */
export function buildQuestion(
  question: unknown,
  geography?: unknown,
  year?: unknown,
): { ok: true; question: string } | { ok: false; error: string } {
  if (typeof question !== "string" || normalizeQuestion(question).length < 10) {
    return { ok: false, error: errorText("validation_error", "question must be at least 10 characters") };
  }
  const parts: string[] = [];
  if (!isBlank(geography)) {
    const geo = String(geography).trim().toUpperCase();
    if (!/^[A-Z]{2,3}$/.test(geo)) {
      return { ok: false, error: errorText("validation_error", "geography must be an ISO country code") };
    }
    parts.push(`geography: ${geo}`);
  }
  if (!isBlank(year)) {
    const y = Number(year);
    if (!Number.isInteger(y) || y < 2000 || y > 2100) {
      return { ok: false, error: errorText("validation_error", "year must be between 2000 and 2100") };
    }
    parts.push(`year: ${y}`);
  }
  const base = normalizeQuestion(question);
  const full = parts.length ? `${base} (${parts.join("; ")})` : base;
  if (full.length > 2000) return { ok: false, error: errorText("validation_error", "question is too long") };
  return { ok: true, question: full };
}

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (signal.aborted) return resolve();
    const timer = setTimeout(done, ms);
    function done() {
      clearTimeout(timer);
      signal.removeEventListener("abort", done);
      resolve();
    }
    signal.addEventListener("abort", done, { once: true });
  });
}

interface StreamTarget {
  setResult(value: CellValue): void;
  address?: string;
}

/** Handles one /summary response. Returns true when the stream is finished. */
function applySummary(summary: EstimateSummary, question: string, address: string | null, set: (v: CellValue) => void): boolean {
  switch (summary.status) {
    case "completed": {
      clearAwaiting(summary.id);
      const tam = summary.results?.find((r) => r.measure === "TAM");
      const value = toExcelNumber(tam?.range?.base);
      set(value === null ? errorText("no_result", "estimate has no TAM base value") : value);
      return true;
    }
    case "awaiting_confirmation": {
      set(CONFIRM_MESSAGE);
      if (markAwaiting({ id: summary.id, question, address })) void showTaskpane();
      return false;
    }
    case "failed":
      clearAwaiting(summary.id);
      set(errorText(summary.error_code || "estimate_failed", "see the estimate in the web app"));
      return true;
    case "cancelled":
      clearAwaiting(summary.id);
      set(errorText("cancelled", "the estimate was cancelled"));
      return true;
    default:
      set(`${CALCULATING_MESSAGE} (${STATUS_LABELS[summary.status] ?? summary.status})`);
      return false;
  }
}

/** The streaming loop behind TAM.ESTIMATE; exported for tests. */
export async function runEstimate(
  question: unknown,
  geography: unknown,
  year: unknown,
  target: StreamTarget,
  signal: AbortSignal,
): Promise<void> {
  const set = (value: CellValue) => {
    if (!signal.aborted) target.setResult(value);
  };
  const built = buildQuestion(question, geography, year);
  if (!built.ok) {
    set(built.error);
    return;
  }
  const fullQuestion = built.question;
  const address = target.address ?? null;
  let estimateId: string | undefined;

  set(CALCULATING_MESSAGE);
  while (!signal.aborted) {
    if (!isSignedIn()) {
      set(SIGN_IN_MESSAGE);
      if (!(await waitForSignIn(signal))) return;
      set(CALCULATING_MESSAGE);
    }
    try {
      if (!estimateId) {
        const key = await deriveIdempotencyKey({ question: fullQuestion, address });
        estimateId = getEstimateForKey(key);
        if (!estimateId) {
          const created = await createEstimate(fullQuestion, key);
          estimateId = created.id;
        }
        rememberEstimate(key, estimateId, address);
      }
      const summary = await getEstimateSummary(estimateId);
      if (applySummary(summary, fullQuestion, address, set)) return;
    } catch (error) {
      const err = toApiError(error);
      if (err.code === "not_authenticated") {
        // The client already tried a refresh; make sure the pane shows sign-in, then wait.
        if (isSignedIn()) signOut();
        continue;
      }
      const retryable = TRANSIENT_CODES.has(err.code) && (estimateId !== undefined || err.code !== "rate_limited");
      if (!retryable) {
        set(errorText(err.code, err.message));
        return;
      }
      set(errorText(err.code, "retrying"));
    }
    await sleep(POLL_INTERVAL_MS, signal);
  }
}

/**
 * Estimates the total addressable market for a question. Shows progress, then the base TAM.
 * @customfunction ESTIMATE
 * @streaming
 * @requiresAddress
 * @param question Market question, for example "Veterinary practice software in India".
 * @param [geography] Optional ISO country code, for example "US".
 * @param [year] Optional target year, for example 2026.
 * @param invocation Streaming invocation supplied by Excel.
 */
export function estimate(
  question: string,
  geography: string | undefined,
  year: number | undefined,
  invocation: CustomFunctions.StreamingInvocation<any>,
): void {
  const controller = new AbortController();
  invocation.onCanceled = () => controller.abort();
  void runEstimate(question, geography, year, invocation, controller.signal);
}

function validateEstimateId(estimateId: unknown): string | null {
  return typeof estimateId === "string" && UUID_RE.test(estimateId.trim()) ? estimateId.trim() : null;
}

/**
 * Returns the low, base and high values of an estimate's measure as a 1x3 spilled range.
 * @customfunction RANGE
 * @param estimateId Estimate id (UUID).
 * @param [measure] "TAM" (default), "SAM" or "SOM".
 * @returns Low, base and high.
 */
export async function range(estimateId: string, measure?: string): Promise<any[][]> {
  const id = validateEstimateId(estimateId);
  if (!id) return [[errorText("validation_error", "estimate_id must be a UUID")]];
  const wanted = (isBlank(measure) ? "TAM" : String(measure).trim().toUpperCase()) as Measure;
  if (!MEASURES.includes(wanted)) return [[errorText("validation_error", "measure must be TAM, SAM or SOM")]];
  if (!isSignedIn()) return [[SIGN_IN_MESSAGE]];

  try {
    const summary = await getEstimateSummary(id);
    if (summary.status !== "completed") {
      if (summary.status === "failed" || summary.status === "cancelled") {
        return [[errorText(summary.error_code || `estimate_${summary.status}`)]];
      }
      return [[`Estimate ${summary.status}; recalculate when complete`]];
    }
    const result = summary.results?.find((r) => r.measure === wanted);
    if (!result) return [[errorText("not_found", `no ${wanted} result`)]];
    const row = [result.range.low, result.range.base, result.range.high].map(toExcelNumber);
    if (row.some((v) => v === null)) return [[errorText("no_result", `${wanted} range is incomplete`)]];
    return [row as number[]];
  } catch (error) {
    const err = toApiError(error);
    if (err.code === "not_authenticated") return [[SIGN_IN_MESSAGE]];
    return [[errorText(err.code, err.message)]];
  }
}

/**
 * Lists the top sources behind an estimate as a spilled table: label, value, tier, URL.
 * @customfunction SOURCE
 * @param estimateId Estimate id (UUID).
 * @returns Header row then one row per source.
 */
export async function source(estimateId: string): Promise<any[][]> {
  const id = validateEstimateId(estimateId);
  if (!id) return [[errorText("validation_error", "estimate_id must be a UUID")]];
  if (!isSignedIn()) return [[SIGN_IN_MESSAGE]];

  try {
    const { results } = await getEstimateSources(id, 10);
    const rows: CellValue[][] = (results ?? []).map((s) => [
      s.label ?? "",
      toExcelNumber(s.value) ?? s.value ?? "",
      s.tier ?? "",
      s.source_url ?? "",
    ]);
    return [SOURCE_HEADER, ...rows];
  } catch (error) {
    const err = toApiError(error);
    if (err.code === "not_authenticated") return [[SIGN_IN_MESSAGE]];
    return [[errorText(err.code, err.message)]];
  }
}
