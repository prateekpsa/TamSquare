import type { ReactNode } from 'react'
import type { Grade } from '../../api/types'
import { compactNumber, positionInRange } from '../../lib/decimal'
import { Callout } from '../ui/Callout'
import { cn } from '../ui/cn'
import { GradeBadge } from './GradeBadge'
import { Money } from './Money'

/** Low–high bar with a tick at the base case. Decoration: the figures beside it carry the values. */
function MiniRange({ range }: { range: { low: string; base: string; high: string } }) {
  // Keep the tick inside the track so it is never clipped at the ends (viewBox units).
  const x = 1.5 + positionInRange(range.base, range.low, range.high) * 97
  return (
    <svg aria-hidden viewBox="0 0 100 8" preserveAspectRatio="none" className="h-2 w-full overflow-visible">
      <rect x="0" y="2" width="100" height="4" rx="2" className="fill-chart-range" />
      <line x1={x} x2={x} y1="0" y2="8" strokeWidth="3" vectorEffect="non-scaling-stroke" strokeLinecap="round" className="stroke-chart-base" />
    </svg>
  )
}

export interface MetricCardProps {
  /** Measure name, e.g. "TAM". */
  title: ReactNode
  titleAs?: 'h2' | 'h3' | 'h4'
  range: { low: string; base: string; high: string }
  currency: string
  grade?: Grade | null
  /** Data period, e.g. "2025". */
  period?: ReactNode
  /** Release date of the newest official input. */
  releaseDate?: ReactNode
  /** Extra line under the title, e.g. "5-year horizon" for SOM. */
  horizon?: ReactNode
  /** Set when methods disagree; `driver` names the input that drives the gap. */
  divergence?: { driver?: string | null } | null
  id?: string
  /** -1 lets a narrative link move focus to the card. */
  tabIndex?: number
  className?: string
}

/** One headline figure: large base value, low–high range, grade, and provenance meta. */
export function MetricCard({
  title,
  titleAs: Title = 'h3',
  range,
  currency,
  grade,
  period,
  releaseDate,
  horizon,
  divergence,
  id,
  tabIndex,
  className,
}: MetricCardProps) {
  const meta = [period && <span key="p">Period {period}</span>, releaseDate && <span key="r">Released {releaseDate}</span>].filter(Boolean)
  return (
    <article id={id} tabIndex={tabIndex} className={cn('flex flex-col gap-1 rounded-lg border border-border bg-surface p-4 shadow-xs', className)}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <Title className="text-base">{title}</Title>
          {horizon && <p className="text-xs text-fg-muted">{horizon}</p>}
        </div>
        {grade && <GradeBadge grade={grade} explain />}
      </div>
      <p className="mt-1 font-heading text-2xl font-semibold text-fg xl:text-3xl">
        <Money value={range.base} currency={currency} />
      </p>
      <p className="text-xs text-fg-muted">Base case</p>
      <div className="mt-2 space-y-1" data-numeric>
        <MiniRange range={range} />
        <p className="flex justify-between gap-2 text-sm text-fg-muted">
          <span>Low {compactNumber(range.low)}</span>
          <span>High {compactNumber(range.high)}</span>
        </p>
      </div>
      {meta.length > 0 && <p className="flex flex-wrap gap-x-3 text-xs text-fg-subtle">{meta}</p>}
      {divergence && (
        <Callout tone="warning" className="mt-2">
          Methods disagree{divergence.driver ? `, mainly because of ${divergence.driver}` : ''}.
        </Callout>
      )}
    </article>
  )
}
