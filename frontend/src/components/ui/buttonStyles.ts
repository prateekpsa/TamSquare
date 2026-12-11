import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from './cn'

export const buttonVariants = cva(
  'inline-flex shrink-0 items-center justify-center gap-2 rounded-md font-medium whitespace-nowrap transition-colors duration-(--motion-fast) ease-standard disabled:cursor-not-allowed disabled:opacity-50 aria-disabled:cursor-progress aria-disabled:opacity-60 enabled:not-aria-disabled:active:translate-y-px [&_svg]:size-4 [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        primary: 'bg-primary text-on-primary hover:bg-primary-hover',
        secondary: 'border border-secondary bg-surface text-secondary hover:bg-secondary-hover',
        ghost: 'text-fg-muted hover:bg-neutral-bg hover:text-fg',
        danger: 'bg-danger text-on-primary hover:bg-danger-hover',
        link: 'h-auto px-0 text-link underline-offset-2 hover:text-link-hover hover:underline',
      },
      size: {
        sm: 'h-8 px-3 text-sm pointer-coarse:h-10',
        md: 'h-10 px-4 text-sm pointer-coarse:h-11',
      },
    },
    compoundVariants: [{ variant: 'link', className: 'h-auto px-0 enabled:active:translate-y-0' }],
    defaultVariants: { variant: 'primary', size: 'md' },
  },
)

/** Button classes for a link that looks like a button (<Link className={buttonClass(...)}>). */
export const buttonClass = (opts: VariantProps<typeof buttonVariants> = {}) => cn(buttonVariants(opts), 'no-underline')
