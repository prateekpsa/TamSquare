import { CheckCircle2, Circle, CircleSlash, Loader2, XCircle } from 'lucide-react'
import type { EstimateStep } from '../../../api/types'
import { Badge } from '../../../components/ui/Badge'
import { ErrorState } from '../../../components/ui/ErrorState'
import { Spinner } from '../../../components/ui/Spinner'
import { formatDate } from '../../../lib/format'
import { useEstimateEvents } from '../hooks/useEstimateEvents'
import { StatusBadge } from './StatusBadge'

const STEPS: [string, string][] = [
  ['parse_question', 'Understand the question'],
  ['map_codes', 'Propose industry codes'],
  ['await_confirmation', 'Confirm codes'],
  ['plan_methods', 'Plan methods'],
  ['fetch_official', 'Fetch official statistics'],
  ['gather_evidence', 'Gather evidence'],
  ['propose_assumptions', 'Propose assumptions'],
  ['calculate', 'Calculate'],
  ['triangulate_and_grade', 'Triangulate and grade'],
  ['write_report', 'Write report'],
]

function Icon({ status }: { status: string }) {
  const c = 'size-5 shrink-0'
  if (status === 'succeeded') return <CheckCircle2 className={`${c} text-green-600`} aria-hidden />
  if (status === 'failed') return <XCircle className={`${c} text-red-600`} aria-hidden />
  if (status === 'running') return <Loader2 className={`${c} animate-spin text-blue-600`} aria-hidden />
  if (status === 'skipped') return <CircleSlash className={`${c} text-slate-400`} aria-hidden />
  return <Circle className={`${c} text-slate-300`} aria-hidden />
}

/** Numbers and short strings from step detail only (never raw objects). */
function summarise(detail: EstimateStep['detail']): string {
  if (!detail) return ''
  return Object.entries(detail)
    .filter(([, v]) => typeof v === 'number' || (typeof v === 'string' && v.length < 80))
    .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${v}`)
    .join(' · ')
}

export function ProgressTimeline({ estimateId }: { estimateId: string }) {
  const { estimate, status, mode, isLoading, error } = useEstimateEvents(estimateId)
  if (isLoading) return <Spinner label="Loading progress…" />
  if (error && !estimate) return <ErrorState title="Could not load progress" error={error} />

  const byName = new Map((estimate?.steps ?? []).map((s) => [s.step, s]))
  const extra = (estimate?.steps ?? []).filter((s) => !STEPS.some(([n]) => n === s.step))
  const rows = [...STEPS.map(([n, label]) => ({ label, step: byName.get(n), name: n })), ...extra.map((s) => ({ label: s.step, step: s, name: s.step }))]

  return (
    <section aria-label="Progress" className="space-y-3">
      <div className="flex items-center gap-2">
        {status && <StatusBadge status={status} />}
        {mode === 'live' && <Badge tone="info">Live</Badge>}
        {mode === 'connecting' && <Badge>Connecting…</Badge>}
        {mode === 'polling' && <Badge tone="warning" title="Live updates unavailable; refreshing every 3 s">Refreshing</Badge>}
      </div>
      <ol className="space-y-2" aria-live="polite">
        {rows.map(({ label, step, name }) => {
          const st = step?.status ?? 'pending'
          const info = summarise(step?.detail ?? null)
          return (
            <li key={name} className="flex gap-3">
              <Icon status={st} />
              <div className="min-w-0 text-sm">
                <p className={st === 'pending' ? 'text-slate-400' : 'font-medium'}>
                  {label} <span className="sr-only">({st})</span>
                </p>
                {(info || step?.finished_at) && (
                  <p className="text-xs text-slate-500">
                    {info}
                    {info && step?.finished_at ? ' · ' : ''}
                    {step?.finished_at ? formatDate(step.finished_at) : ''}
                  </p>
                )}
              </div>
            </li>
          )
        })}
      </ol>
    </section>
  )
}
