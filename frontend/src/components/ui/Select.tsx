import { ChevronDown } from 'lucide-react'
import type { Ref, SelectHTMLAttributes } from 'react'
import { cn } from './cn'
import { controlClass } from './controlStyles'
import { useFieldControl } from './fieldContext'

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  ref?: Ref<HTMLSelectElement>
}

/**
 * Native <select>, styled. Chosen over Radix Select on purpose: native keyboard and
 * mobile pickers, works in plain forms and with react-hook-form register(), and with
 * userEvent.selectOptions in tests.
 */
export function Select({ className, children, ...props }: SelectProps) {
  const p = useFieldControl(props)
  return (
    <div className={cn('relative', className)}>
      <select className={cn(controlClass, 'h-10 appearance-none pr-9 pointer-coarse:h-11')} {...p}>
        {children}
      </select>
      <ChevronDown aria-hidden className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-fg-muted" />
    </div>
  )
}
