import { Tabs as T } from 'radix-ui'
import { useEffect, useRef, type ComponentProps } from 'react'
import { cn } from './cn'
import { useScrollEdges } from './useScrollEdges'

/** Radix Tabs: arrow keys move between tabs, Home/End jump. Control `value` to sync with the URL. */
export const Tabs = T.Root

/** Bring the selected tab into view inside its own scroller (never scrolls the page). */
function revealActive(list: HTMLElement) {
  const active = list.querySelector<HTMLElement>('[data-state="active"]')
  if (!active || list.scrollWidth <= list.clientWidth) return
  const left = active.offsetLeft - (list.clientWidth - active.offsetWidth) / 2
  list.scrollTo({ left: Math.max(0, left), behavior: 'auto' })
}

/**
 * Tab strip. On narrow screens it scrolls sideways: the edges fade while more tabs are hidden,
 * and the selected tab is scrolled into view when it changes.
 */
export function TabsList({ className, ref, ...props }: ComponentProps<typeof T.List>) {
  const scroll = useScrollEdges<HTMLDivElement>()
  const node = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const list = node.current
    if (!list) return
    revealActive(list)
    const mo = new MutationObserver(() => revealActive(list))
    mo.observe(list, { attributes: true, attributeFilter: ['data-state'], subtree: true })
    return () => mo.disconnect()
  }, [])

  return (
    <T.List
      ref={(el) => {
        node.current = el
        scroll.ref(el)
        if (typeof ref === 'function') ref(el)
        else if (ref) ref.current = el
      }}
      {...scroll.attrs}
      className={cn('scroll-fade flex gap-1 overflow-x-auto border-b border-border [scrollbar-width:none]', className)}
      {...props}
    />
  )
}

export function TabsTrigger({ className, ...props }: ComponentProps<typeof T.Trigger>) {
  return (
    <T.Trigger
      className={cn(
        '-mb-px inline-flex h-10 shrink-0 focus-visible:-outline-offset-2 items-center gap-2 border-b-2 border-transparent px-3 font-heading text-sm text-fg-muted transition-colors duration-(--motion-fast) hover:text-fg disabled:cursor-not-allowed disabled:opacity-50 pointer-coarse:h-11 data-[state=active]:border-accent data-[state=active]:font-semibold data-[state=active]:text-fg-heading [&_svg]:size-4',
        className,
      )}
      {...props}
    />
  )
}

export function TabsContent({ className, ...props }: ComponentProps<typeof T.Content>) {
  return <T.Content className={cn('pt-4 focus-visible:outline-offset-4', className)} {...props} />
}
