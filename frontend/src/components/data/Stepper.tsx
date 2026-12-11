import { CheckCircle2, Circle, CircleSlash, Loader2, XCircle } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '../ui/cn'

export type StepStatus = 'pending' | 'running' | 'succeeded' | 'failed' | 'skipped'

export interface StepperItem {
  id: string
  label: ReactNode
  status: StepStatus | (string & {})
  /** Short detail under the label (counts, timings). */
  detail?: ReactNode
  /** What the step is doing; shown only while it runs. */
  hint?: ReactNode
}

const STATUS_TEXT: Record<string, string> = {
  pending: 'not started',
  running: 'in progress',
  succeeded: 'done',
  failed: 'failed',
  skipped: 'skipped',
}

function StepIcon({ status }: { status: string }) {
  const c = 'size-5 shrink-0'
  if (status === 'succeeded') return <CheckCircle2 aria-hidden className={cn(c, 'text-success-fg')} />
  if (status === 'failed') return <XCircle aria-hidden className={cn(c, 'text-danger-fg')} />
  if (status === 'running') return <Loader2 aria-hidden className={cn(c, 'animate-spin text-info-fg')} />
  if (status === 'skipped') return <CircleSlash aria-hidden className={cn(c, 'text-fg-subtle')} />
  return <Circle aria-hidden className={cn(c, 'text-border-strong')} />
}

/** Vertical list of pipeline steps with status icons and a connecting line. */
export function Stepper({ steps, className, 'aria-label': ariaLabel }: { steps: StepperItem[]; className?: string; 'aria-label'?: string }) {
  return (
    <ol aria-label={ariaLabel} className={cn('flex flex-col', className)}>
      {steps.map((s, i) => {
        const last = i === steps.length - 1
        return (
          <li key={s.id} aria-current={s.status === 'running' ? 'step' : undefined} className="flex gap-3">
            <div className="flex flex-col items-center">
              <StepIcon status={s.status} />
              {!last && <span aria-hidden className={cn('my-1 w-px flex-1', s.status === 'succeeded' ? 'bg-success-fg' : 'bg-border')} />}
            </div>
            <div className={cn('min-w-0 flex-1 text-sm', !last && 'pb-4')}>
              <div className={cn(s.status === 'running' && '-mt-1 -mb-1 rounded-md bg-surface-brand px-2 py-1')}>
                <p
                  className={cn(
                    s.status === 'pending' ? 'text-fg-subtle' : 'font-medium text-fg',
                    s.status === 'running' && 'font-semibold text-fg-heading',
                    s.status === 'failed' && 'text-danger-fg',
                  )}
                >
                  {s.label} <span className="sr-only">({STATUS_TEXT[s.status] ?? s.status})</span>
                </p>
                {s.status === 'running' && s.hint && <p className="text-xs text-fg-muted">{s.hint}</p>}
                {s.detail && <p className={cn('text-xs', s.status === 'failed' ? 'text-danger-fg' : 'text-fg-muted')}>{s.detail}</p>}
              </div>
            </div>
          </li>
        )
      })}
    </ol>
  )
}
