import { cva, type VariantProps } from 'class-variance-authority'
import type { ButtonHTMLAttributes, ReactNode, Ref } from 'react'
import { cn } from './cn'

const iconButtonVariants = cva(
  'inline-flex shrink-0 items-center justify-center rounded-md transition-colors duration-(--motion-fast) ease-standard disabled:cursor-not-allowed disabled:opacity-50 enabled:active:translate-y-px [&_svg]:size-4',
  {
    variants: {
      variant: {
        ghost: 'text-fg-muted hover:bg-neutral-bg hover:text-fg',
        secondary: 'border border-secondary bg-surface text-secondary hover:bg-secondary-hover',
        primary: 'bg-primary text-on-primary hover:bg-primary-hover',
      },
      size: { sm: 'size-8 pointer-coarse:size-10', md: 'size-10 pointer-coarse:size-11' },
    },
    defaultVariants: { variant: 'ghost', size: 'md' },
  },
)

export interface IconButtonProps
  extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'children'>,
    VariantProps<typeof iconButtonVariants> {
  /** Accessible name; also shown as the native tooltip. Required: the button has no visible text. */
  label: string
  icon: ReactNode
  ref?: Ref<HTMLButtonElement>
}

export function IconButton({ label, icon, variant, size, className, type = 'button', title, ...rest }: IconButtonProps) {
  return (
    <button
      type={type}
      aria-label={label}
      title={title ?? label}
      className={cn(iconButtonVariants({ variant, size }), className)}
      {...rest}
    >
      <span aria-hidden className="contents">
        {icon}
      </span>
    </button>
  )
}
