import { Tooltip as T } from 'radix-ui'
import { createContext, useContext, type ReactNode } from 'react'
import { cn } from './cn'

const SharedProvider = createContext(false)

/**
 * One provider at the app root: moving from one tooltip to the next skips the open delay.
 * A Tooltip rendered without it (tests, isolated components) falls back to its own provider.
 */
export function TooltipProvider({ children }: { children: ReactNode }) {
  return (
    <SharedProvider.Provider value>
      <T.Provider delayDuration={300} skipDelayDuration={300}>
        {children}
      </T.Provider>
    </SharedProvider.Provider>
  )
}

/**
 * Hover/focus hint for an element that already has an accessible name.
 * Never put the only copy of essential information in a tooltip.
 */
export function Tooltip({
  content,
  children,
  side = 'top',
  className,
}: {
  content: ReactNode
  /** One focusable element. */
  children: ReactNode
  side?: 'top' | 'right' | 'bottom' | 'left'
  className?: string
}) {
  const shared = useContext(SharedProvider)
  const tip = (
    <T.Root>
      <T.Trigger asChild>{children}</T.Trigger>
      <T.Portal>
        <T.Content
          side={side}
          sideOffset={6}
          className={cn(
            'z-(--z-tooltip) max-w-xs rounded-sm bg-surface-inverse px-2 py-1 text-xs text-fg-inverse shadow-sm animate-fade-in',
            className,
          )}
        >
          {content}
          <T.Arrow className="fill-surface-inverse" />
        </T.Content>
      </T.Portal>
    </T.Root>
  )
  return shared ? tip : <T.Provider delayDuration={300}>{tip}</T.Provider>
}
