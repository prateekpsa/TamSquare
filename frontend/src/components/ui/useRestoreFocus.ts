import { useCallback, useLayoutEffect, useRef } from 'react'

/**
 * Focus return for overlays opened by state rather than a Radix Trigger.
 * Radix only refocuses its own Trigger on close, so without one focus would drop to <body>.
 * Remember the element focused when `open` becomes true (a layout effect runs before Radix's
 * FocusScope moves focus inside) and give the result to the content's `onCloseAutoFocus`.
 */
export function useRestoreFocus(open: boolean) {
  const returnTo = useRef<HTMLElement | null>(null)
  useLayoutEffect(() => {
    if (!open) return
    const el = document.activeElement
    returnTo.current = el instanceof HTMLElement && el !== document.body ? el : null
  }, [open])
  return useCallback((event: Event) => {
    const el = returnTo.current
    returnTo.current = null
    if (!el?.isConnected) return
    event.preventDefault()
    el.focus()
  }, [])
}
