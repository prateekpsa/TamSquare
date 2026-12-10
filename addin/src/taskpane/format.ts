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
