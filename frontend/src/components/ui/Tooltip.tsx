import { Tooltip as T } from 'radix-ui'
import type { ReactNode } from 'react'
import { cn } from './cn'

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
  return (
    <T.Provider delayDuration={300}>
      <T.Root>
        <T.Trigger asChild>{children}</T.Trigger>
        <T.Portal>
          <T.Content
            side={side}
            sideOffset={6}
            className={cn(
              'z-(--z-toast) max-w-xs rounded-sm bg-surface-inverse px-2 py-1 text-xs text-fg-inverse shadow-sm animate-fade-in',
              className,
            )}
          >
            {content}
            <T.Arrow className="fill-surface-inverse" />
          </T.Content>
        </T.Portal>
      </T.Root>
    </T.Provider>
  )
}
