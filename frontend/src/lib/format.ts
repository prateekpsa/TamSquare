import { compactNumber } from './decimal'

/** Compact money: formatMoney("158600000.000000", "USD") → "USD 158.6M". */
export function formatMoney(value: string, currency: string): string {
  const n = compactNumber(value)
  return n === '—' ? n : `${currency} ${n}`
}

/** "USD 412M (318M–530M)". */
export function formatRange(r: { low: string; base: string; high: string }, currency: string): string {
  return `${formatMoney(r.base, currency)} (${compactNumber(r.low)}–${compactNumber(r.high)})`
}

const dateFmt = new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short' })

/** "2026-12-10T09:05:11Z" → "10 Dec 2026, 09:05" (local time). */
export function formatDate(iso: string): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : dateFmt.format(d)
}

/** "45s", "3m 12s", "1h 05m": how long something took (whole seconds). */
export function formatDuration(ms: number): string {
  const total = Math.max(0, Math.round(ms / 1000))
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  if (h) return `${h}h ${String(m).padStart(2, '0')}m`
  if (m) return `${m}m ${String(s).padStart(2, '0')}s`
  return `${s}s`
}
