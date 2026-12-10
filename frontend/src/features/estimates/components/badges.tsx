import { tierExplanation } from './tiers'

const COLORS: Record<string, string> = {
  A: 'bg-green-100 text-green-900',
  B: 'bg-blue-100 text-blue-900',
  C: 'bg-amber-100 text-amber-900',
  D: 'bg-red-100 text-red-900',
}

export function TierBadge({ tier }: { tier: string }) {
  return (
    <span title={tierExplanation(tier)} className={`rounded px-1.5 py-0.5 text-xs font-semibold ${COLORS[tier] ?? 'bg-gray-100'}`}>
      Tier {tier}
      <span className="sr-only"> ({tierExplanation(tier)})</span>
    </span>
  )
}

export function GradeBadge({ grade }: { grade: string }) {
  return (
    <span title={`Confidence grade ${grade} (A best, D weakest)`} className={`rounded px-1.5 py-0.5 text-xs font-semibold ${COLORS[grade] ?? 'bg-gray-100'}`}>
      Grade {grade}
    </span>
  )
}
