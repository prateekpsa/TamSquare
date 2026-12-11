import { AlertDialog as A } from 'radix-ui'
import type { ReactNode } from 'react'
import { Button } from './Button'
import { cn } from './cn'
import { overlayClass } from './Dialog'
import { useRestoreFocus } from './useRestoreFocus'

export interface ConfirmDialogProps {
  open: boolean
  onOpenChange(open: boolean): void
  title: ReactNode
  description: ReactNode
  confirmLabel: string
  cancelLabel?: string
  /** `danger` for destructive actions (cancel run, disable source). */
  tone?: 'primary' | 'danger'
  loading?: boolean
  onConfirm(): void
  className?: string
}

/**
 * Confirmation for an action that is hard to undo. Uses Radix AlertDialog:
 * focus starts on Cancel, and clicking outside does not dismiss it.
 * The confirm button does not close the dialog by itself: close it from onConfirm
 * (or after the mutation settles) so a failure can stay visible.
 */
export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel,
  cancelLabel = 'Cancel',
  tone = 'primary',
  loading = false,
  onConfirm,
  className,
}: ConfirmDialogProps) {
  const restoreFocus = useRestoreFocus(open)
  return (
    <A.Root open={open} onOpenChange={onOpenChange}>
      <A.Portal>
        <A.Overlay className={overlayClass} />
        <A.Content
          onCloseAutoFocus={restoreFocus}
          className={cn(
            'fixed inset-x-4 top-1/2 z-(--z-dialog) mx-auto max-w-dialog -translate-y-1/2 rounded-lg bg-surface p-5 shadow-lg animate-fade-in focus:outline-none data-[state=closed]:animate-fade-out',
            className,
          )}
        >
          <A.Title className="text-lg">{title}</A.Title>
          <A.Description className="mt-2 text-sm text-fg-muted">{description}</A.Description>
          <div className="mt-5 flex justify-end gap-2">
            <A.Cancel asChild>
              <Button variant="secondary">{cancelLabel}</Button>
            </A.Cancel>
            <Button variant={tone} loading={loading} onClick={onConfirm}>
              {confirmLabel}
            </Button>
          </div>
        </A.Content>
      </A.Portal>
    </A.Root>
  )
}
