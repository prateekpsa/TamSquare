import type { Range } from '../../../api/types'
import { cn } from '../../../components/ui'

const KEYS = [
  ['low', 'Low'],
  ['base', 'Base'],
  ['high', 'High'],
] as const

/**
 * A low / base / high range with every value labelled.
 * `inline` is a quiet one-liner for trees and rows; `tiles` gives the base value the weight on a card.
 */
export function RangeStrip({
  range,
  format,
  variant = 'inline',
  className,
}: {
  range: Range
  format: (value: string) => string
  variant?: 'inline' | 'tiles'
  className?: string
}) {
  if (variant === 'tiles')
    return (
      <dl className={cn('grid grid-cols-3 gap-2', className)}>
        {KEYS.map(([k, label]) => (
          <div key={k} className={cn('min-w-0 rounded-md px-2 py-2 sm:px-3', k === 'base' ? 'bg-surface-brand' : 'bg-surface-muted')}>
            <dt className="text-xs font-medium text-fg-muted">{label}</dt>
            <dd data-numeric className={cn('text-xs whitespace-nowrap text-fg sm:text-sm', k === 'base' ? 'font-semibold' : 'font-medium')}>
              {format(range[k])}
            </dd>
          </div>
        ))}
      </dl>
    )
  return (
    <dl className={cn('inline-flex flex-wrap items-baseline gap-x-3 gap-y-0.5 text-xs', className)}>
      {KEYS.map(([k, label]) => (
        <div key={k} className="flex items-baseline gap-1">
          <dt className="text-fg-subtle">{label}</dt>
          <dd data-numeric className={k === 'base' ? 'font-semibold text-fg' : 'text-fg-muted'}>
            {format(range[k])}
          </dd>
        </div>
      ))}
    </dl>
  )
}
