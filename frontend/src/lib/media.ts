import { useSyncExternalStore } from 'react'

/** Tailwind's breakpoints, as the media queries the layout actually uses. */
const BREAKPOINTS = { sm: '(min-width: 40rem)', md: '(min-width: 48rem)', lg: '(min-width: 64rem)', xl: '(min-width: 80rem)' } as const

/**
 * Subscribes to a media query. `fallback` is the answer where matchMedia is missing
 * (jsdom in unit tests) and during server rendering.
 */
export function useMediaQuery(query: string, fallback: boolean): boolean {
  return useSyncExternalStore(
    (notify) => {
      if (typeof window.matchMedia !== 'function') return () => {}
      const mq = window.matchMedia(query)
      mq.addEventListener('change', notify)
      return () => mq.removeEventListener('change', notify)
    },
    () => (typeof window.matchMedia === 'function' ? window.matchMedia(query).matches : fallback),
    () => fallback,
  )
}

/**
 * True from the given breakpoint up. Lets a page render a table on desktop and a card list on phones
 * without keeping both in the DOM. Assumes wide when matchMedia is missing (tests).
 */
export function useIsWide(from: keyof typeof BREAKPOINTS = 'md'): boolean {
  return useMediaQuery(BREAKPOINTS[from], true)
}
