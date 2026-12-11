import { Checkbox as C } from 'radix-ui'
import { Check, Minus } from 'lucide-react'
import { useId, type ReactNode } from 'react'
import { cn } from './cn'

export interface CheckboxProps {
  checked: boolean | 'indeterminate'
  onCheckedChange(checked: boolean): void
  /** Visible label. Omit only when an aria-label is given. */
  label?: ReactNode
  'aria-label'?: string
  disabled?: boolean
  id?: string
  className?: string
}

export function Checkbox({ checked, onCheckedChange, label, disabled, id, className, ...aria }: CheckboxProps) {
  const auto = useId()
  const cid = id ?? auto
  return (
    <span className={cn('inline-flex items-center gap-2', className)}>
      <C.Root
        id={cid}
        checked={checked}
        disabled={disabled}
        onCheckedChange={(v) => onCheckedChange(v === true)}
        aria-label={aria['aria-label']}
        className="inline-flex size-4 shrink-0 cursor-pointer items-center justify-center rounded-sm border border-border-strong bg-surface text-on-primary transition-colors duration-(--motion-fast) pointer-coarse:size-5 disabled:cursor-not-allowed disabled:opacity-50 data-[state=checked]:border-primary data-[state=checked]:bg-primary data-[state=indeterminate]:border-primary data-[state=indeterminate]:bg-primary"
      >
        <C.Indicator>
          {checked === 'indeterminate' ? <Minus aria-hidden className="size-3" /> : <Check aria-hidden className="size-3" />}
        </C.Indicator>
      </C.Root>
      {label && (
        <label htmlFor={cid} className={cn('text-sm', disabled ? 'cursor-not-allowed text-fg-subtle' : 'cursor-pointer text-fg')}>
          {label}
        </label>
      )}
    </span>
  )
}
