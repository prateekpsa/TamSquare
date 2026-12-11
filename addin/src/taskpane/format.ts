// Display helpers. Decimal strings are formatted with string operations only (no float maths).

const UUID_SOURCE = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}";

/** "412000000.500000" → "412,000,000.5"; non-numeric strings are returned unchanged. */
export function formatDecimal(value: string | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(String(value).trim());
  if (!match) return String(value);
  const [, sign, intPart, fracPart = ""] = match;
  const grouped = intPart.replace(/^0+(?=\d)/, "").replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const frac = fracPart.replace(/0+$/, "");
  return `${sign}${grouped}${frac ? `.${frac}` : ""}`;
}

export const TIER_LABELS: Record<string, string> = {
  A: "Official statistics",
  B: "Regulatory filings",
  C: "Company or report with disclosed method",
  D: "Press or figure without traceable method",
};

/** Industry and product classification systems the API accepts, in menu order. */
export const SYSTEMS = ["naics_2022", "nace_r2_1", "nic_2008", "isic_r4", "hs_2022", "uk_sic_2007"];

const SYSTEM_LABELS: Record<string, string> = {
  naics_2022: "NAICS 2022",
  nace_r2_1: "NACE Rev. 2.1",
  nic_2008: "NIC 2008",
  isic_r4: "ISIC Rev. 4",
  hs_2022: "HS 2022",
  uk_sic_2007: "UK SIC 2007",
};

/** "naics_2022" → "NAICS 2022"; unknown ids fall back to upper case with spaces. */
export function systemLabel(system: string): string {
  return SYSTEM_LABELS[system] ?? system.replace(/_/g, " ").toUpperCase();
}

/** Model confidence "0.91" → "91%". Values above 1 are taken as percentages already. */
export function formatConfidence(value: string | null | undefined): string | null {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(value);
  if (!Number.isFinite(n) || n < 0) return null;
  return `${Math.round(n <= 1 ? n * 100 : n)}%`;
}

/** "awaiting_confirmation" → "awaiting confirmation". The stylesheet capitalises the first letter. */
export function statusText(status: string): string {
  return status.replace(/_/g, " ");
}

export type Tone = "info" | "success" | "warning" | "danger" | "neutral";

export function statusTone(status: string): Tone {
  switch (status) {
    case "queued":
    case "parsing":
    case "running":
      return "info";
    case "completed":
      return "success";
    case "awaiting_confirmation":
      return "warning";
    case "failed":
      return "danger";
    default:
      return "neutral";
  }
}

/** Statuses after which the estimate can still change without the user doing anything. */
export function isInProgress(status: string): boolean {
  return status === "queued" || status === "parsing" || status === "running";
}

const FAILURE_REASONS: Record<string, string> = {
  unprocessable_question:
    "The question could not be turned into a market definition. Rephrase it as a market-sizing question (product, buyer, geography).",
  insufficient_data: "There was not enough reliable evidence to set a central value.",
  dependency_unavailable: "A service the estimate depends on (the language model or a data source) was unavailable.",
  internal_error: "Something went wrong on our side.",
  rate_limited: "A usage limit was reached while the estimate ran.",
};

/** Plain-language reason for a failed estimate, from the summary's `error_code`. */
export function failureReason(code: string | null | undefined): string {
  return (code && FAILURE_REASONS[code]) || "The estimate stopped before it could finish.";
}

/** A source value with its currency and unit, without repeating the currency ("USD 5 USD"). */
export function formatSourceValue(value: string, currency: string | null, unit: string | null): string {
  const parts = [currency, formatDecimal(value)];
  if (unit && unit !== currency) parts.push(unit);
  return parts.filter(Boolean).join(" ");
}

/**
 * Finds the estimate behind a cell: a UUID inside a TAM.* formula, a UUID carried by the cell, or
 * (for TAM.ESTIMATE, whose formula holds only the question) the id the function recorded.
 */
export function estimateIdFromCell(
  cell: { address: string; formula: string; value: unknown },
  lookupByAddress: (address: string) => string | undefined,
): string | null {
  const uuid = new RegExp(UUID_SOURCE, "i");
  const formula = cell.formula ?? "";
  const tamCall = /TAM\.(ESTIMATE|RANGE|SOURCE)\s*\(/i.exec(formula);
  const inFormula = uuid.exec(formula);
  if (inFormula) return inFormula[0].toLowerCase();
  if (tamCall) {
    const recorded = lookupByAddress(cell.address);
    if (recorded) return recorded;
  }
  const inValue = typeof cell.value === "string" ? uuid.exec(cell.value) : null;
  return inValue ? inValue[0].toLowerCase() : null;
}
