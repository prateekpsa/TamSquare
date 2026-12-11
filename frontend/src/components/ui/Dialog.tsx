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
  className?: string
}

/** Modal dialog; Radix traps focus, restores it on close and closes on Escape. */
export function Dialog({ open, onOpenChange, title, description, children, footer, size = 'default', className }: DialogProps) {
  const restoreFocus = useRestoreFocus(open)
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className={overlayClass} />
        <D.Content
          onCloseAutoFocus={restoreFocus}
          className={cn(
            'fixed inset-x-4 top-1/2 z-(--z-dialog) mx-auto max-h-viewport-inset -translate-y-1/2 overflow-y-auto overscroll-contain rounded-lg bg-surface p-5 shadow-lg animate-fade-in focus:outline-none data-[state=closed]:animate-fade-out',
            size === 'wide' ? 'max-w-dialog-wide' : 'max-w-dialog',
            className,
          )}
        >
          <div className="mb-3 flex items-start justify-between gap-4">
            <D.Title className="text-lg">{title}</D.Title>
            <D.Close aria-label="Close" className={closeClass}>
              <X aria-hidden className="size-4" />
            </D.Close>
          </div>
          {description ? (
            <D.Description className="mb-3 text-sm text-fg-muted">{description}</D.Description>
          ) : (
            <D.Description className="sr-only">{title}</D.Description>
          )}
          {children}
          {footer && <div className="mt-5 flex justify-end gap-2">{footer}</div>}
        </D.Content>
      </D.Portal>
    </D.Root>
  )
}
export { closeClass as dialogCloseClass }
