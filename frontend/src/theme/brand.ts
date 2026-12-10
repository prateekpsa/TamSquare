// Brand identity for the app: names, tagline and logo assets. To rebrand, swap the
// files in src/assets/brand/ and edit brand.json (which the build also reads for the
// page title, theme-color meta tag, favicon and web manifest; see vite/brand-meta.ts).
import logoHorizontal from '../assets/brand/logo-horizontal.png'
import logoVertical from '../assets/brand/logo-vertical.png'
import logomark192 from '../assets/brand/logomark-192.png'
import logomark512 from '../assets/brand/logomark-512.png'
import identity from './brand.json'

export const brand = {
  productName: identity.productName,
  companyName: identity.companyName,
  appTitle: identity.appTitle,
  tagline: identity.tagline,
  description: identity.description,
  logos: {
    /** Primary lockup. Full colour; never recolour, stretch or add effects. */
    horizontal: { src: logoHorizontal, width: 1300, height: 380, alt: identity.companyName },
    /** Secondary lockup, wordmark under the mark. */
    vertical: { src: logoVertical, width: 1500, height: 1500, alt: identity.companyName },
    /** Mark only, for small spaces (collapsed sidebar, login panel). */
    mark: { src: logomark512, width: 512, height: 512, alt: identity.companyName },
    markSmall: { src: logomark192, width: 192, height: 192, alt: identity.companyName },
  },
} as const

export type LogoVariant = keyof typeof brand.logos
