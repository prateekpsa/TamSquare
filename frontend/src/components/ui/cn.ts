import { clsx, type ClassValue } from 'clsx'
import { extendTailwindMerge } from 'tailwind-merge'
import { fontFamilies } from '../../theme/tokens'

// tailwind-merge must know our custom font families: otherwise `font-heading` is
// read as a font weight and `cn('font-heading', 'font-semibold')` would drop one.
// Colour tokens (text-fg, bg-surface…) need no registration: tailwind-merge treats
// any non-size `text-*` / `bg-*` value as a colour.
const twMerge = extendTailwindMerge({
  override: {
    theme: { font: [...fontFamilies] },
    classGroups: {
      'font-weight': [{ font: ['thin', 'extralight', 'light', 'normal', 'medium', 'semibold', 'bold', 'extrabold', 'black'] }],
    },
  },
})

/** Join class names; later Tailwind classes win over earlier conflicting ones. */
export const cn = (...inputs: ClassValue[]) => twMerge(clsx(inputs))
