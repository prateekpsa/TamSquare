import { Decimal, compactNumber, toDecimal } from '../../../lib/decimal'

/** How to read a number: an assumption's or fact's unit ("percent", "money", "count", …) and currency. */
export interface UnitSpec {
  unit?: string | null
  currency?: string | null
}

const group = (int: string) => int.replace(/\B(?=(\d{3})+(?!\d))/g, ',')

/** "2400000" → "2,400,000"; "25.000000" → "25"; "0.4567" → "0.46". Falls back to a dash. */
export function formatPlain(value: string, maxDp = 2): string {
  const d = toDecimal(value)
  if (!d) return '—'
  const [int, frac] = d.toDecimalPlaces(maxDp, Decimal.ROUND_HALF_UP).toFixed().split('.')
  return frac ? `${group(int)}.${frac}` : group(int)
}

const isMoney = (u: UnitSpec) => u.unit === 'money' || !!u.currency

/** How a number is dressed for its unit: "USD " before, "%" or " units" after. */
function dress(spec: UnitSpec): { prefix: string; suffix: string } {
  const unit = spec.unit ?? ''
  if (unit === 'percent') return { prefix: '', suffix: '%' }
  if (isMoney(spec)) return { prefix: spec.currency ? `${spec.currency} ` : '', suffix: '' }
  if (!unit || unit === 'count' || unit === 'ratio') return { prefix: '', suffix: '' }
  return { prefix: '', suffix: ` ${unit}` }
}

function plainNumber(value: string, spec: UnitSpec, mode: 'exact' | 'compact'): string {
  if (mode === 'compact') return compactNumber(value)
  return spec.unit === 'ratio' ? formatPlain(value, 4) : formatPlain(value)
}

/**
 * A value with its unit beside it. `exact` keeps every digit ("USD 1,250", "35%");
 * `compact` abbreviates large amounts ("USD 158.6M") for calculation totals.
 */
export function formatUnitValue(value: string, spec: UnitSpec = {}, mode: 'exact' | 'compact' = 'exact'): string {
  if (toDecimal(value) === null) return '—'
  const { prefix, suffix } = dress(spec)
  return `${prefix}${plainNumber(value, spec, mode)}${suffix}`
}

/** "25–50%", "USD 1,000–2,000": the unit is said once, not at both ends. */
export function formatUnitRange(low: string, high: string, spec: UnitSpec = {}, mode: 'exact' | 'compact' = 'exact'): string {
  if (toDecimal(low) === null || toDecimal(high) === null) return '—'
  const { prefix, suffix } = dress(spec)
  return `${prefix}${plainNumber(low, spec, mode)}–${plainNumber(high, spec, mode)}${suffix}`
}

/** The unit as a short suffix for an input: "%", "USD", "" when there is nothing to show. */
export function unitSuffix(spec: UnitSpec): string {
  if (spec.unit === 'percent') return '%'
  if (isMoney(spec)) return spec.currency ?? ''
  if (!spec.unit || spec.unit === 'count' || spec.unit === 'ratio') return ''
  return spec.unit
}

/** One-line help for an input, from its unit. */
export function unitHint(spec: UnitSpec): string | undefined {
  if (spec.unit === 'percent') return 'A percentage, 0 to 100.'
  if (isMoney(spec)) return spec.currency ? `An amount in ${spec.currency}.` : 'A money amount.'
  if (spec.unit === 'count') return 'A whole or decimal count.'
  if (spec.unit === 'ratio') return 'A ratio, for example 0.35.'
  return undefined
}

const ACRONYMS: Record<string, string> = {
  arpa: 'ARPA',
  arpu: 'ARPU',
  tam: 'TAM',
  sam: 'SAM',
  som: 'SOM',
  sme: 'SME',
  smes: 'SMEs',
  cagr: 'CAGR',
  gdp: 'GDP',
  usd: 'USD',
  eur: 'EUR',
  gbp: 'GBP',
  inr: 'INR',
}

const capital = (w: string) => ACRONYMS[w.toLowerCase()] ?? w.charAt(0).toUpperCase() + w.slice(1)

/** "bottom_up" → "Bottom up", "insufficient_data" → "Insufficient data". */
export function humanize(s: string): string {
  const t = s.replace(/_/g, ' ').trim()
  return t.charAt(0).toUpperCase() + t.slice(1)
}

/**
 * Method formula ids and node expressions as people read them:
 * "count_x_adoption_x_arpa" → "Count × Adoption × ARPA", "firms × adoption × spend" → "Firms × Adoption × Spend".
 */
export function prettyFormula(s: string): string {
  return s
    .replace(/_x_/g, ' × ')
    .replace(/_/g, ' ')
    .replace(/[A-Za-z][A-Za-z]*/g, (w) => (w === 'x' ? '×' : capital(w)))
}

/** A trailing-zero-free number: "0.70" → "0.7". */
export const trimZeros = (s: string) => (s.includes('.') ? s.replace(/\.?0+$/, '') : s)

/** A method weight (a fraction of 1) as a percentage: "0.70" → "70%". */
export function formatWeight(w: string): string {
  const d = toDecimal(w)
  if (!d) return w
  return `${trimZeros(d.mul(100).toDecimalPlaces(1, Decimal.ROUND_HALF_UP).toFixed())}%`
}

const dayFmt = new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeZone: 'UTC' })

/** "2025-06-30" → "30 Jun 2025". Release dates are calendar dates, so there is no time or time-zone shift. */
export function formatDay(iso: string | null | undefined, empty = '—'): string {
  if (!iso) return empty
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : dayFmt.format(d)
}
