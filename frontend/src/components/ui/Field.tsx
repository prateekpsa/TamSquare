import { useId, type ReactNode } from 'react'
import { cn } from './cn'
import { FieldContext } from './fieldContext'

export interface FieldProps {
  label: ReactNode
  /** Help text under the control. */
  hint?: ReactNode
  /** Validation message; marks the control aria-invalid. */
  error?: ReactNode
  required?: boolean
  /** Use when the control renders its own id (e.g. one passed to a register() call). */
  id?: string
  /** Extra element beside the label, e.g. a character counter. */
  aside?: ReactNode
  className?: string
  children: ReactNode
}

/** Label + control + hint + error, wired for screen readers. */
export function Field({ label, hint, error, required = false, id, aside, className, children }: FieldProps) {
  const auto = useId()
  const controlId = id ?? auto
  const hintId = hint ? `${controlId}-hint` : undefined
  const errorId = error ? `${controlId}-error` : undefined
  const describedBy = [hintId, errorId].filter(Boolean).join(' ') || undefined
  return (
    <FieldContext value={{ id: controlId, describedBy, invalid: !!error, required }}>
      <div className={cn('flex flex-col gap-1.5', className)}>
        <div className="flex items-baseline justify-between gap-2">
          <label htmlFor={controlId} className="text-sm font-medium text-fg">
            {label}
            {required && (
              <span aria-hidden className="ml-0.5 text-danger-fg">
                *
              </span>
            )}
          </label>
          {aside && <span className="text-xs text-fg-subtle">{aside}</span>}
        </div>
        {children}
        {hint && (
          <p id={hintId} className="text-xs text-fg-subtle">
            {hint}
          </p>
        )}
        {error && (
          <p id={errorId} className="text-xs font-medium text-danger-fg">
            {error}
          </p>
        )}
      </div>
    </FieldContext>
  )
}
