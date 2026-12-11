import type { ReactNode } from 'react'
import { AccentRule } from '../brand/AccentRule'
import { cn } from '../ui/cn'
import { Breadcrumbs, type Crumb } from './Breadcrumbs'

/** Page title block: breadcrumbs, sentence-case H1 with the magenta accent rule, description, actions. */
export function PageHeader({
  title,
  description,
  actions,
  breadcrumbs,
  meta,
  className,
}: {
  title: ReactNode
  description?: ReactNode
  actions?: ReactNode
  breadcrumbs?: Crumb[]
  /** Badges or a meta line under the title (status, owner, dates). */
  meta?: ReactNode
  className?: string
}) {
  return (
    <header className={cn('mb-6 space-y-3', className)}>
      {breadcrumbs && breadcrumbs.length > 0 && <Breadcrumbs items={breadcrumbs} />}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 space-y-2">
          <h1 className="text-2xl text-balance wrap-break-word lg:text-3xl">{title}</h1>
          <AccentRule />
          {meta && <div className="flex flex-wrap items-center gap-2 text-sm text-fg-muted">{meta}</div>}
          {description && <p className="max-w-prose text-fg-muted">{description}</p>}
        </div>
        {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </header>
  )
}
