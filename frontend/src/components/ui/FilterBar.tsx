import { X } from 'lucide-react'
import type { ReactNode } from 'react'
import { Button } from './Button'
import { cn } from './cn'

/**
 * Row of list filters. Put each control in a <Field label="…"> so every filter has a visible
 * label. "Clear filters" sits inline after the controls (same row, so the bar never changes height
 * when it appears) and only shows while a filter is active.
 */
export function FilterBar({
  children,
  filtered,
  onClear,
  label = 'Filters',
  className,
}: {
  children: ReactNode
  filtered: boolean
  onClear(): void
  label?: string
  className?: string
}) {
  return (
    <div role="group" aria-label={label} className={cn('flex flex-wrap items-end gap-x-3 gap-y-3', className)}>
      {children}
      {/* `invisible` keeps the slot (no layout shift) and takes the button out of the tab order and the a11y tree. */}
      <Button variant="ghost" size="sm" onClick={onClear} className={cn('self-end', !filtered && 'invisible')}>
        <X aria-hidden />
        Clear filters
      </Button>
    </div>
  )
}
