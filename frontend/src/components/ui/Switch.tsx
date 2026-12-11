import { Switch as S } from 'radix-ui'
import { useId, type ReactNode } from 'react'
import { cn } from './cn'

export interface SwitchProps {
  checked: boolean
  onCheckedChange(checked: boolean): void
  /** Visible label. Omit only when an aria-label is given. */
  label?: ReactNode
  'aria-label'?: string
  disabled?: boolean
  id?: string
  className?: string
}

/** On/off control (role="switch"). Space toggles it. */
export function Switch({ checked, onCheckedChange, label, disabled, id, className, ...aria }: SwitchProps) {
  const auto = useId()
  const sid = id ?? auto
  return (
    <span className={cn('inline-flex items-center gap-2', className)}>
      <S.Root
        id={sid}
        checked={checked}
        onCheckedChange={onCheckedChange}
        disabled={disabled}
        aria-label={aria['aria-label']}
        className="inline-flex h-5 w-9 shrink-0 pointer-coarse:h-6 pointer-coarse:w-11 cursor-pointer items-center rounded-full bg-border-strong p-0.5 transition-colors duration-(--motion-fast) disabled:cursor-not-allowed disabled:opacity-50 data-[state=checked]:bg-primary"
      >
        <S.Thumb className="block size-4 rounded-full bg-surface shadow-xs transition-transform duration-(--motion-fast) ease-standard pointer-coarse:size-5 data-[state=checked]:translate-x-4 pointer-coarse:data-[state=checked]:translate-x-5" />
      </S.Root>
      {label && (
        <label htmlFor={sid} className={cn('text-sm', disabled ? 'cursor-not-allowed text-fg-subtle' : 'cursor-pointer text-fg')}>
          {label}
        </label>
      )}
    </span>
  )
}
