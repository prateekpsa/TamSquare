import type { Tier } from '../../api/types'
import { cn } from '../ui/cn'
import { tierExplanation } from './tiers'

const TIER_CLASS: Record<string, string> = {
  A: 'border-tier-a text-tier-a',
  B: 'border-tier-b text-tier-b',
  C: 'border-tier-c text-tier-c',
  D: 'border-tier-d text-tier-d',
}

/** Source tier: an outlined badge, with the tier's meaning for screen readers and on hover. */
export function TierBadge({ tier, className }: { tier: Tier; className?: string }) {
  const text = tierExplanation(tier)
  return (
    <span
      title={text}
      className={cn(
        'inline-flex items-center rounded-sm border bg-surface px-1.5 py-px text-xs font-semibold whitespace-nowrap',
        TIER_CLASS[tier] ?? 'border-border-strong text-fg-muted',
        className,
      )}
    >
      Tier {tier}
      {/* The meaning only: "Tier A" is already the visible text, so do not read it twice. */}
      <span className="sr-only"> ({text.replace(/^Tier [A-Z]:\s*/, '')})</span>
    </span>
  )
}
