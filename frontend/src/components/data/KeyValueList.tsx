import type { ReactNode } from 'react'
import { cn } from '../ui/cn'

export interface KeyValueItem {
  label: ReactNode
  value: ReactNode
}

/** Label/value pairs as a description list (fact details, run metadata). */
export function KeyValueList({ items, className }: { items: KeyValueItem[]; className?: string }) {
  return (
    <dl className={cn('divide-y divide-border text-sm', className)}>
      {items.map((it, i) => (
        <div key={i} className="grid gap-1 py-2 sm:grid-cols-3 sm:gap-4">
          <dt className="text-fg-muted">{it.label}</dt>
          <dd className="text-fg sm:col-span-2">{it.value === '' || it.value == null ? '—' : it.value}</dd>
        </div>
      ))}
    </dl>
  )
}
