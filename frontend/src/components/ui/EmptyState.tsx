import type { ReactNode } from 'react'
import { cn } from './cn'

export function EmptyState({
  title,
  description,
  action,
  icon,
  className,
}: {
  title: string
  description?: ReactNode
  action?: ReactNode
  /** A line icon from lucide-react. */
  icon?: ReactNode
  className?: string
}) {
  return (
    <div className={cn('flex flex-col items-center gap-2 rounded-lg border border-dashed border-border-strong bg-surface p-8 text-center', className)}>
      {icon && (
        <span aria-hidden className="mb-1 inline-flex size-10 items-center justify-center rounded-full bg-surface-brand text-primary [&_svg]:size-5">
          {icon}
        </span>
      )}
      <p className="font-heading font-semibold text-fg-heading">{title}</p>
      {description && <p className="max-w-prose text-sm text-fg-muted">{description}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}
