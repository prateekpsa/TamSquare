import { cva } from 'class-variance-authority'
import { AlertTriangle, CheckCircle2, Info, XCircle } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from './cn'

const calloutVariants = cva('flex gap-3 rounded-md border p-3 text-sm', {
  variants: {
    tone: {
      info: 'border-info-border bg-info-bg text-info-fg',
      success: 'border-success-border bg-success-bg text-success-fg',
      warning: 'border-warning-border bg-warning-bg text-warning-fg',
      danger: 'border-danger-border bg-danger-bg text-danger-fg',
    },
  },
  defaultVariants: { tone: 'info' },
})
const ICONS = { info: Info, success: CheckCircle2, warning: AlertTriangle, danger: XCircle }
export type CalloutTone = keyof typeof ICONS

/**
 * Inline message box. It is not announced by default: pass role="alert" for an error
 * that appears after an action, or role="status" for a polite update.
 */
export function Callout({
  tone = 'info',
  title,
  children,
  action,
  role,
  className,
}: {
  tone?: CalloutTone
  title?: ReactNode
  children?: ReactNode
  action?: ReactNode
  role?: 'alert' | 'status'
  className?: string
}) {
  const Icon = ICONS[tone]
  return (
    <div role={role} className={cn(calloutVariants({ tone }), className)}>
      <Icon aria-hidden className="mt-0.5 size-4 shrink-0" />
      <div className="min-w-0 flex-1">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className={cn(title && 'mt-0.5', 'text-fg')}>{children}</div>}
        {action && <div className="mt-2">{action}</div>}
      </div>
    </div>
  )
}
