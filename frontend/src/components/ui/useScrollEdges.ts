import { useCallback, useEffect, useRef, useState } from 'react'

export interface ScrollEdges {
  /** Content is hidden past the left edge. */
  start: boolean
  /** Content is hidden past the right edge. */
  end: boolean
}

/**
 * Tracks whether a horizontal scroller has content hidden on either side, so it can show the
 * `.scroll-fade` affordance (data-fade-start / data-fade-end) and become keyboard-scrollable.
 * Returns a callback ref for the scroller and the current edges.
 */
export function useScrollEdges<T extends HTMLElement>() {
  const [el, setEl] = useState<T | null>(null)
  const [edges, setEdges] = useState<ScrollEdges>({ start: false, end: false })
  const last = useRef(edges)

  const measure = useCallback((node: T) => {
    const max = node.scrollWidth - node.clientWidth
    const left = Math.abs(node.scrollLeft)
    // 1px tolerance: fractional scroll positions never quite reach the end.
    const next = { start: left > 1, end: max - left > 1 }
    if (next.start !== last.current.start || next.end !== last.current.end) {
      last.current = next
      setEdges(next)
    }
  }, [])

  useEffect(() => {
    if (!el) return
    const update = () => measure(el)
    update()
    el.addEventListener('scroll', update, { passive: true })
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(update)
    ro?.observe(el)
    // A scroller's size also changes when its content does (table rows, tabs added).
    for (const child of Array.from(el.children)) ro?.observe(child)
    return () => {
      el.removeEventListener('scroll', update)
      ro?.disconnect()
    }
  }, [el, measure])

  const attrs = {
    'data-fade-start': edges.start ? '' : undefined,
    'data-fade-end': edges.end ? '' : undefined,
  }
  return { ref: setEl, edges, attrs, scrollable: edges.start || edges.end }
}
