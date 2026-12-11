import type { Grade } from '../../api/types'
import { cn } from '../ui/cn'
import { Popover, PopoverContent, PopoverTrigger } from '../ui/Popover'

// Literal class names so Tailwind generates them; colours come from the grade-* tokens.
const GRADE_CLASS: Record<string, string> = {
  A: 'bg-grade-a text-grade-a-fg',
  B: 'bg-grade-b text-grade-b-fg',
  C: 'bg-grade-c text-grade-c-fg',
  D: 'bg-grade-d text-grade-d-fg',
  E: 'bg-grade-e text-grade-e-fg',
}

const BADGE = 'inline-flex items-center rounded-sm px-2 py-0.5 text-xs font-semibold whitespace-nowrap'

/**
 * What the grade means, from the solution plan: it rests on source tier, data age and how
 * closely the methods agree. Only the two ends of the scale are defined there.
 */
const SCALE: [string, string, string][] = [
  ['A', 'A', 'Official statistics that are recent, with methods that agree closely.'],
  ['B', 'B and C', 'In between. SOM is graded C or lower by default because it rests mostly on assumptions.'],
  ['D', 'D', 'Mostly web evidence, or a single method.'],
]

function GradeExplainer({ grade }: { grade: string }) {
  return (
    <div className="space-y-2">
      <p className="font-semibold text-fg-heading">Evidence grade {grade}</p>
      <p className="text-fg-muted">
        How much to trust a figure. It reflects the tier of the sources, how old the data is and how closely the methods agree.
      </p>
      <dl className="space-y-1">
        {SCALE.map(([g, label, text]) => (
          <div key={g} className={cn('flex gap-2 rounded-sm px-1 py-0.5', label.includes(grade) && 'bg-surface-brand')}>
            <dt className={cn(BADGE, 'h-fit w-14 shrink-0 justify-center whitespace-nowrap', GRADE_CLASS[g])}>{label}</dt>
            <dd className="text-xs text-fg">{text}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}

/**
 * Evidence grade of a result or method: a filled badge (tiers are outlined, so the two never look alike).
 * With `explain`, the badge becomes a button that opens a short note on what the grades mean.
 */
export function GradeBadge({ grade, className, explain = false }: { grade: Grade; className?: string; explain?: boolean }) {
  const cls = cn(BADGE, GRADE_CLASS[grade] ?? GRADE_CLASS.E, className)
  if (!explain)
    return (
      <span title={`Evidence grade ${grade} (A strongest, E weakest)`} className={cls}>
        Grade {grade}
      </span>
    )
  return (
    <Popover>
      <PopoverTrigger
        className={cn(cls, 'cursor-help underline decoration-dotted underline-offset-2 hover:opacity-90')}
        title="What does this grade mean?"
      >
        Grade {grade}
        <span className="sr-only"> (what does this grade mean?)</span>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-80">
        <GradeExplainer grade={grade} />
      </PopoverContent>
    </Popover>
  )
}
