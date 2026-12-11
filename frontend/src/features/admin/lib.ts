import { useSyncExternalStore } from 'react'

const WIDE = '(min-width: 768px)'

/**
 * True from the `md` breakpoint up. Lets a page render a table on desktop and a card list on
 * phones without duplicating the content in the DOM. Assumes wide when matchMedia is missing (tests).
 */
export function useIsWide(): boolean {
  return useSyncExternalStore(
    (notify) => {
      const mq = window.matchMedia?.(WIDE)
      mq?.addEventListener('change', notify)
      return () => mq?.removeEventListener('change', notify)
    },
    () => window.matchMedia?.(WIDE).matches ?? true,
    () => true,
  )
}

const rtf = new Intl.RelativeTimeFormat('en', { numeric: 'auto' })
const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ['year', 365 * 86_400],
  ['month', 30 * 86_400],
  ['week', 7 * 86_400],
  ['day', 86_400],
  ['hour', 3_600],
  ['minute', 60],
]

/** "3 hours ago", "yesterday", "in 2 days". Falls back to the input if it is not a date. */
export function timeAgo(iso: string, now: number = Date.now()): string {
  const t = Date.parse(iso)
  if (Number.isNaN(t)) return iso
  const seconds = Math.round((t - now) / 1000)
  const abs = Math.abs(seconds)
  if (abs < 45) return 'just now'
  for (const [unit, size] of UNITS) {
    if (abs >= size) return rtf.format(Math.round(seconds / size), unit)
  }
  return rtf.format(Math.round(seconds / 60), 'minute')
}

/** Age in hours of an ISO timestamp (Infinity if it is not a date). */
export function ageHours(iso: string, now: number = Date.now()): number {
  const t = Date.parse(iso)
  return Number.isNaN(t) ? Infinity : (now - t) / 3_600_000
}
