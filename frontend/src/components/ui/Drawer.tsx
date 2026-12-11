import { Dialog as D } from 'radix-ui'
import { X } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from './cn'
import { dialogCloseClass } from './Dialog'
import { useRestoreFocus } from './useRestoreFocus'

export interface DrawerProps {
  open: boolean
  onOpenChange(open: boolean): void
  title: ReactNode
  description?: ReactNode
  children?: ReactNode
  footer?: ReactNode
  side?: 'right' | 'left'
  /** A request is in flight: Escape, the close button and outside clicks are ignored. */
  busy?: boolean
  className?: string
}

/** Side panel built on Radix Dialog (focus trap, Escape, focus restore). */
export function Drawer({ open, onOpenChange, title, description, children, footer, side = 'right', busy = false, className }: DrawerProps) {
  const restoreFocus = useRestoreFocus(open)
  return (
    <D.Root open={open} onOpenChange={(o) => !(busy && !o) && onOpenChange(o)}>
      <D.Portal>
        <D.Overlay className="fixed inset-0 z-(--z-drawer) bg-overlay animate-fade-in data-[state=closed]:animate-fade-out" />
        <D.Content
          onCloseAutoFocus={restoreFocus}
          className={cn(
            'fixed inset-y-0 z-(--z-drawer) flex w-full max-w-drawer flex-col bg-surface shadow-lg focus:outline-none',
            side === 'right'
              ? 'right-0 animate-slide-in-right data-[state=closed]:animate-slide-out-right'
              : 'left-0 animate-slide-in-left data-[state=closed]:animate-slide-out-left',
            className,
          )}
        >
          <div className="flex items-start justify-between gap-4 border-b border-border p-4">
            <div className="min-w-0">
              <D.Title className="text-lg">{title}</D.Title>
              <D.Description className={description ? 'text-sm text-fg-muted' : 'sr-only'}>
                {description ?? title}
              </D.Description>
            </div>
            <D.Close aria-label="Close" disabled={busy} className={dialogCloseClass}>
              <X aria-hidden className="size-4" />
            </D.Close>
          </div>
          <div className="flex-1 overflow-y-auto overscroll-contain p-4">{children}</div>
          {footer && <div className="flex justify-end gap-2 border-t border-border p-4">{footer}</div>}
        </D.Content>
      </D.Portal>
    </D.Root>
  )
}
