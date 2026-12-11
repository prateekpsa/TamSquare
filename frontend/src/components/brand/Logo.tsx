import { cva, type VariantProps } from 'class-variance-authority'
import { brand, type LogoVariant } from '../../theme/brand'
import { cn } from '../ui/cn'

// Height steps per lockup. The smallest step is the minimum legible size: do not go below it.
// Padding is the clear space the brand guide asks for around the logo.
const logoVariants = cva('block w-auto max-w-none select-none', {
  variants: {
    variant: { horizontal: '', vertical: '', mark: '', markSmall: '' },
    size: { sm: '', md: '', lg: '' },
  },
  compoundVariants: [
    { variant: 'horizontal', size: 'sm', className: 'h-7 p-0.5' },
    { variant: 'horizontal', size: 'md', className: 'h-9 p-1' },
    { variant: 'horizontal', size: 'lg', className: 'h-14 p-1.5' },
    { variant: 'vertical', size: 'sm', className: 'h-20 p-1' },
    { variant: 'vertical', size: 'md', className: 'h-28 p-1.5' },
    { variant: 'vertical', size: 'lg', className: 'h-40 p-2' },
    { variant: ['mark', 'markSmall'], size: 'sm', className: 'h-7 p-0.5' },
    { variant: ['mark', 'markSmall'], size: 'md', className: 'h-10 p-1' },
    { variant: ['mark', 'markSmall'], size: 'lg', className: 'h-16 p-1.5' },
  ],
  defaultVariants: { variant: 'horizontal', size: 'md' },
})

export interface LogoProps extends VariantProps<typeof logoVariants> {
  /** Hide from assistive tech when the company name is already in adjacent text. */
  decorative?: boolean
  className?: string
}

/**
 * Preferred Square logo, unaltered: full colour, original aspect ratio, no effects.
 * Only height is set; width follows. Place on white or a light surface.
 */
export function Logo({ variant = 'horizontal', size, decorative = false, className }: LogoProps) {
  const logo = brand.logos[(variant ?? 'horizontal') as LogoVariant]
  return (
    <img
      src={logo.src}
      width={logo.width}
      height={logo.height}
      alt={decorative ? '' : logo.alt}
      draggable={false}
      className={cn(logoVariants({ variant, size }), className)}
    />
  )
}
