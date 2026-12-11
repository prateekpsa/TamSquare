// String-number helpers: values arrive as decimal strings; never use float maths on them.
import Decimal from 'decimal.js'

export { Decimal }

export function toDecimal(value: string | number | null | undefined): Decimal | null {
  if (value === null || value === undefined || value === '') return null
  try {
    const d = new Decimal(value)
    return d.isFinite() ? d : null
  } catch {
    return null
  }
}

const UNITS: [Decimal, string][] = [
  [new Decimal('1e12'), 'T'],
  [new Decimal('1e9'), 'B'],
  [new Decimal('1e6'), 'M'],
  [new Decimal('1e3'), 'K'],
]

function trimZeros(s: string): string {
  return s.includes('.') ? s.replace(/\.?0+$/, '') : s
}

/** "158600000.000000" → "158.6M"; dp = max decimals kept. */
export function compactNumber(value: string, dp = 1): string {
  const d = toDecimal(value)
  if (!d) return '—'
  const abs = d.abs()
  for (const [size, suffix] of UNITS) {
    if (abs.gte(size)) return trimZeros(d.div(size).toFixed(dp, Decimal.ROUND_HALF_UP)) + suffix
  }
  return trimZeros(d.toFixed(dp, Decimal.ROUND_HALF_UP))
}

/** Grouped plain number: "34512.000000" → "34,512". */
export function formatNumber(value: string, dp = 0): string {
  const d = toDecimal(value)
  if (!d) return '—'
  const [int, frac] = d.toFixed(dp, Decimal.ROUND_HALF_UP).split('.')
  const grouped = int.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return frac ? `${grouped}.${frac}` : grouped
}

/** "0.4500" (fraction) → "45%"; pass isFraction=false for values already in percent. */
export function formatPercent(value: string, dp = 1, isFraction = true): string {
  const d = toDecimal(value)
  if (!d) return '—'
  return `${trimZeros((isFraction ? d.mul(100) : d).toFixed(dp, Decimal.ROUND_HALF_UP))}%`
}

/** Where `value` sits between `low` and `high`, 0 to 1 (clamped); 0.5 when the range has no width. For drawing only. */
export function positionInRange(value: string, low: string, high: string): number {
  const v = toDecimal(value)
  const lo = toDecimal(low)
  const hi = toDecimal(high)
  if (!v || !lo || !hi || hi.lte(lo)) return 0.5
  return Math.min(1, Math.max(0, v.sub(lo).div(hi.sub(lo)).toNumber()))
}
