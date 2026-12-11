import type { VariantProps } from 'class-variance-authority'
import type { ButtonHTMLAttributes, MouseEvent, Ref } from 'react'
import { buttonVariants } from './buttonStyles'
import { cn } from './cn'

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  loading?: boolean
  ref?: Ref<HTMLButtonElement>
}

/**
 * While `loading` the button stays focusable (aria-disabled, not disabled): a keyboard user who
 * presses it keeps their place, and a screen reader hears the button's own name plus "busy"
 * instead of a second "Working…" status. Clicks and form submits are swallowed until it ends.
 */
export function Button({ variant, size, loading = false, disabled, className, children, type = 'button', onClick, ...rest }: ButtonProps) {
  const handleClick = (e: MouseEvent<HTMLButtonElement>) => {
    if (loading) {
      e.preventDefault()
      return
    }
    onClick?.(e)
  }
  return (
    <button
      type={type}
      disabled={disabled}
      aria-disabled={loading || undefined}
      aria-busy={loading || undefined}
      onClick={handleClick}
      className={cn(buttonVariants({ variant, size }), className)}
      {...rest}
    >
      {loading && <span aria-hidden className="size-4 animate-spin rounded-full border-2 border-current border-t-transparent" />}
      {children}
    </button>
  )
}
