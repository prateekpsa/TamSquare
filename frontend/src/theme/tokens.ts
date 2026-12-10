// Typed token NAMES for code that can't use a class (Recharts, canvas, maps from
// domain values to tones). No values live here: every name resolves to a CSS
// variable defined in theme.css. Keep these lists in step with theme.css.

export const colorTokens = [
  'surface', 'surface-muted', 'surface-brand', 'surface-inverse', 'overlay',
  'fg', 'fg-muted', 'fg-subtle', 'fg-inverse', 'fg-heading', 'link', 'link-hover',
  'border', 'border-strong',
  'primary', 'primary-hover', 'on-primary', 'secondary', 'secondary-hover', 'accent', 'focus', 'selection',
  'success-bg', 'success-fg', 'success-border',
  'warning-bg', 'warning-fg', 'warning-border',
  'danger-bg', 'danger-fg', 'danger-border', 'danger', 'danger-hover',
  'info-bg', 'info-fg', 'info-border',
  'neutral-bg', 'neutral-fg',
  'grade-a', 'grade-a-fg', 'grade-b', 'grade-b-fg', 'grade-c', 'grade-c-fg',
  'grade-d', 'grade-d-fg', 'grade-e', 'grade-e-fg',
  'tier-a', 'tier-b', 'tier-c', 'tier-d',
  'chart-1', 'chart-2', 'chart-3', 'chart-4', 'chart-5', 'chart-6',
  'chart-range', 'chart-base', 'chart-axis', 'chart-grid', 'chart-cursor',
  'table-header', 'table-header-fg',
] as const
export type ColorToken = (typeof colorTokens)[number]

/** CSS reference to a colour token, for SVG/JS props: fill={cssColor('chart-1')}. */
export const cssColor = (token: ColorToken) => `var(--color-${token})` as const

/** Series colours in the brand doughnut order (navy, petrol, teal, aqua, magenta, lemon). */
export const chartSeries = ['chart-1', 'chart-2', 'chart-3', 'chart-4', 'chart-5', 'chart-6'] as const satisfies readonly ColorToken[]

export const fontFamilies = ['sans', 'heading', 'mono'] as const
export const radii = ['sm', 'md', 'lg', 'xl'] as const
export const shadows = ['xs', 'sm', 'lg'] as const

export type Tone = 'neutral' | 'info' | 'success' | 'warning' | 'danger'

/** Grade → filled-badge token. Unknown grades fall back to E (neutral). */
export const gradeToken = { A: 'grade-a', B: 'grade-b', C: 'grade-c', D: 'grade-d', E: 'grade-e' } as const
export type GradeKey = keyof typeof gradeToken

/** Source tier → outline-badge token. */
export const tierToken = { A: 'tier-a', B: 'tier-b', C: 'tier-c', D: 'tier-d' } as const
export type TierKey = keyof typeof tierToken
