import { ChevronRight } from 'lucide-react'
import { Fragment } from 'react'
import { Link } from 'react-router'

export interface Crumb {
  label: string
  /** Omit for the current page (the last crumb). */
  to?: string
}

/**
 * Trail of links ending in the current page. It stays on one line: earlier crumbs keep their
 * width (up to a cap) and the current page, usually the longest label, takes what is left and
 * truncates with an ellipsis. The full label is in the native tooltip.
 */
export function Breadcrumbs({ items }: { items: Crumb[] }) {
  return (
    <nav aria-label="Breadcrumb" className="min-w-0">
      <ol className="flex items-center gap-1 text-sm text-fg-muted">
        {items.map((c, i) => (
          <Fragment key={i}>
            {i > 0 && (
              <li aria-hidden className="inline-flex shrink-0">
                <ChevronRight className="size-3.5 text-fg-subtle" />
              </li>
            )}
            {c.to ? (
              <li className="max-w-48 shrink-0">
                <Link to={c.to} title={c.label} className="block truncate rounded-sm text-fg-muted hover:text-link focus-visible:-outline-offset-2">
                  {c.label}
                </Link>
              </li>
            ) : (
              <li className="min-w-0 truncate">
                <span aria-current="page" title={c.label} className="text-fg">
                  {c.label}
                </span>
              </li>
            )}
          </Fragment>
        ))}
      </ol>
    </nav>
  )
}
