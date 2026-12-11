import { useEffect, useRef, useState, type RefObject } from 'react'
import { useLocation } from 'react-router'
import { brand } from '../../theme/brand'

/** Fallback page names until the page's own <h1> is on screen (which then becomes the title). */
export function routeTitle(pathname: string): string {
  if (pathname === '/') return 'Estimates'
  if (pathname === '/estimates/new') return 'New estimate'
  if (pathname.startsWith('/estimates/')) return 'Estimate'
  if (pathname.startsWith('/sources')) return 'Sources'
  if (pathname.startsWith('/admin/audit')) return 'Audit log'
  if (pathname.startsWith('/admin/users')) return 'Users'
  return 'Page not found'
}

const MAX_TITLE = 70

export const documentTitle = (page: string) => {
  const short = page.length > MAX_TITLE ? `${page.slice(0, MAX_TITLE - 1).trimEnd()}…` : page
  return `${short} · ${brand.productName}`
}

/**
 * What a full page load would do, for client-side navigation:
 *  - sets document.title ("Estimates · TamSquare"; the page's <h1> refines it once rendered),
 *  - scrolls to the top and moves focus to <main>, so keyboard and screen-reader users start
 *    at the new content instead of wherever the clicked link was,
 *  - returns a short message for a polite live region announcing the new page.
 * The first render is left alone: the browser already does the right thing on load.
 */
export function useRouteChrome(main: RefObject<HTMLElement | null>): string {
  const { pathname } = useLocation()
  const [announcement, setAnnouncement] = useState('')
  const previous = useRef(pathname)

  useEffect(() => {
    let page = routeTitle(pathname)
    document.title = documentTitle(page)

    const moved = previous.current !== pathname
    previous.current = pathname
    const el = main.current
    if (moved && el) {
      document.documentElement.scrollTop = 0
      el.focus({ preventScroll: true })
    }

    // Announce once the title has settled, not for every intermediate state.
    let timer: ReturnType<typeof setTimeout> | undefined
    const announce = () => {
      clearTimeout(timer)
      if (moved) timer = setTimeout(() => setAnnouncement(page), 250)
    }
    announce()

    let observer: MutationObserver | undefined
    const refine = () => {
      const h1 = el?.querySelector('h1')?.textContent?.trim()
      if (!h1) return false
      page = h1
      document.title = documentTitle(page)
      announce()
      return true
    }
    if (el && !refine()) {
      observer = new MutationObserver(() => {
        if (refine()) observer?.disconnect()
      })
      observer.observe(el, { childList: true, subtree: true })
    }
    return () => {
      clearTimeout(timer)
      observer?.disconnect()
    }
  }, [pathname, main])

  return announcement
}
