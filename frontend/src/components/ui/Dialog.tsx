import { Dialog as D } from 'radix-ui'
import { X } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from './cn'
import { useRestoreFocus } from './useRestoreFocus'

export const overlayClass = 'fixed inset-0 z-(--z-dialog) bg-overlay animate-fade-in data-[state=closed]:animate-fade-out'
const closeClass =
  'inline-flex size-8 shrink-0 items-center justify-center rounded-md text-fg-muted transition-colors duration-(--motion-fast) hover:bg-neutral-bg hover:text-fg pointer-coarse:size-11'

export interface DialogProps {
  open: boolean
  onOpenChange(open: boolean): void
  title: ReactNode
  description?: ReactNode
  children?: ReactNode
  footer?: ReactNode
  /** `wide` for forms with two columns. */
  size?: 'default' | 'wide'
  /** A request is in flight: Escape, the close button and outside clicks are ignored so the form is not wiped mid-save. */
  busy?: boolean
  className?: string
}

/** Modal dialog; Radix traps focus, restores it on close and closes on Escape. */
export function Dialog({ open, onOpenChange, title, description, children, footer, size = 'default', busy = false, className }: DialogProps) {
  const restoreFocus = useRestoreFocus(open)
  return (
    <D.Root open={open} onOpenChange={(o) => !(busy && !o) && onOpenChange(o)}>
      <D.Portal>
        <D.Overlay className={overlayClass} />
        <D.Content
          onCloseAutoFocus={restoreFocus}
          className={cn(
            'fixed inset-x-4 top-1/2 z-(--z-dialog) mx-auto flex max-h-viewport-inset -translate-y-1/2 flex-col rounded-lg bg-surface shadow-lg animate-fade-in focus:outline-none data-[state=closed]:animate-fade-out',
            size === 'wide' ? 'max-w-dialog-wide' : 'max-w-dialog',
            className,
          )}
        >
          <div className="flex items-start justify-between gap-4 px-5 pt-5 pb-3">
            <D.Title className="text-lg">{title}</D.Title>
            <D.Close aria-label="Close" disabled={busy} className={closeClass}>
              <X aria-hidden className="size-4" />
            </D.Close>
          </div>
          {description ? (
            <D.Description className="px-5 pb-3 text-sm text-fg-muted">{description}</D.Description>
          ) : (
            <D.Description className="sr-only">{title}</D.Description>
          )}
          {/* Only the body scrolls: the title and the actions stay in view on long forms. */}
          <div className={cn('min-h-0 flex-1 overflow-y-auto overscroll-contain px-5', footer ? 'pb-4' : 'pb-5')}>{children}</div>
          {footer && <div className="flex justify-end gap-2 border-t border-border px-5 py-4">{footer}</div>}
        </D.Content>
      </D.Portal>
    </D.Root>
  )
}
export { closeClass as dialogCloseClass }
