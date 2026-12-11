import { Suspense, useEffect, useRef, useState } from 'react'
import { Outlet } from 'react-router'
import { MobileNav } from './MobileNav'
import { OfflineBanner } from './OfflineBanner'
import { PageSkeleton } from './PageSkeleton'
import { Sidebar } from './Sidebar'
import { TopBar } from './TopBar'
import { useRouteChrome } from './useRouteChrome'
import { useSidebarCollapsed } from './useSidebarCollapsed'

/**
 * Signed-in frame: top bar, sidebar (a sheet below lg) and the single <main> landmark.
 * Pages render inside <main> and must not add their own.
 */
export function AppShell() {
  const [collapsed, toggle] = useSidebarCollapsed()
  const [navOpen, setNavOpen] = useState(false)
  const main = useRef<HTMLElement>(null)
  const announcement = useRouteChrome(main)

  // The nav sheet is a small-screen control: close it if the window grows to the sidebar layout.
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const wide = window.matchMedia('(min-width: 64rem)')
    const onChange = () => wide.matches && setNavOpen(false)
    wide.addEventListener('change', onChange)
    return () => wide.removeEventListener('change', onChange)
  }, [])

  return (
    <div className="min-h-dvh bg-surface-muted">
      <a
        href="#main"
        className="sr-only rounded-md bg-surface px-4 py-2 text-sm font-semibold shadow-lg focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-(--z-toast)"
      >
        Skip to content
      </a>
      <TopBar onOpenNav={() => setNavOpen(true)} />
      <MobileNav open={navOpen} onOpenChange={setNavOpen} />
      <div className="flex">
        <Sidebar collapsed={collapsed} onToggle={toggle} />
        <main ref={main} id="main" tabIndex={-1} className="min-w-0 flex-1 px-4 py-6 focus:outline-none lg:px-8 lg:py-8">
          <div className="mx-auto max-w-content">
            <OfflineBanner />
            <Suspense fallback={<PageSkeleton />}>
              <Outlet />
            </Suspense>
          </div>
        </main>
      </div>
      {/* Tells screen-reader users which page they landed on after a client-side navigation. */}
      <div aria-live="polite" className="sr-only">
        {announcement}
      </div>
    </div>
  )
}
