import type { ReactNode } from 'react'
import { cn } from './cn'

export function Card({
  title,
  titleAs: Title = 'h2',
  description,
  actions,
  children,
  className,
}: {
  title?: ReactNode
  /** Heading level for the title, so cards fit the page outline (h2 under the page h1 by default). */
  titleAs?: 'h2' | 'h3' | 'h4'
  description?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={cn('rounded-lg border border-border bg-surface p-4 shadow-xs', className)}>
      {(title || actions) && (
        <header className="mb-3 flex items-start justify-between gap-2">
          <div className="min-w-0">
            {title && <Title className="text-base">{title}</Title>}
            {description && <p className="mt-0.5 text-sm text-fg-muted">{description}</p>}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  )
}
