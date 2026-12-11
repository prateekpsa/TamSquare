import { Clock } from 'lucide-react'
import { useEffect, useState } from 'react'
import { TERMINAL_STATUSES, type EstimateStep } from '../../../api/types'
import { StatusBadge, Stepper, type StepperItem } from '../../../components/data'
import { Badge, Callout, cn, ErrorState, Spinner } from '../../../components/ui'
import { formatDate } from '../../../lib/format'
import { useEstimateEvents, type EventsMode } from '../hooks/useEstimateEvents'
import { formatElapsed, STEPS, stepHint, stepLabel, summariseDetail } from './steps'

/** Known steps in order (pending when not started yet), then any extra steps the server reports. */
function stepperItems(steps: EstimateStep[]): StepperItem[] {
  const byName = new Map(steps.map((s) => [s.step, s]))
  const extra = steps.filter((s) => !STEPS.some(([n]) => n === s.step))
  const rows = [
    ...STEPS.map(([name, label]) => ({ name, label, step: byName.get(name) })),
    ...extra.map((s) => ({ name: s.step, label: stepLabel(s.step), step: s })),
  ]
  return rows.map(({ name, label, step }) => {
    const info = summariseDetail(step?.detail ?? null)
    const done = step?.finished_at ? formatDate(step.finished_at) : ''
    return {
      id: name,
      label,
      status: step?.status ?? 'pending',
      detail: info || done ? [info, done].filter(Boolean).join(' · ') : undefined,
      hint: stepHint(name),
    }
  })
}

/** Static step list (no live connection): used for finished runs. */
export function StepTimeline({ steps, label = 'Pipeline steps' }: { steps: EstimateStep[]; label?: string }) {
  return <Stepper aria-label={label} steps={stepperItems(steps)} />
}

function earliestStart(steps: EstimateStep[], createdAt?: string): number | null {
  const times = steps
    .map((s) => (s.started_at ? Date.parse(s.started_at) : NaN))
    .filter((t) => !Number.isNaN(t))
  if (times.length) return Math.min(...times)
  const c = createdAt ? Date.parse(createdAt) : NaN
  return Number.isNaN(c) ? null : c
}

function useNow(running: boolean) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!running) return
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [running])
  return now
}

function ConnectionIndicator({ mode, reconnecting }: { mode: EventsMode; reconnecting: boolean }) {
  if (mode === 'done') return null
  let badge
  if (mode === 'live')
    badge = (
      <Badge tone="success">
        <span aria-hidden className="size-2 rounded-full bg-success-fg" />
        Live
      </Badge>
    )
  else if (mode === 'polling')
    badge = (
      <Badge tone="warning" title="Live updates unavailable; refreshing every 3 s">
        Polling
      </Badge>
    )
  else badge = reconnecting ? <Badge tone="warning">Reconnecting…</Badge> : <Badge>Connecting…</Badge>
  return (
    <span className="inline-flex items-center gap-1">
      <span className="sr-only">Connection:</span>
      {badge}
    </span>
  )
}

const STEP_COUNT = STEPS.length
const SEGMENT: Record<string, string> = {
  succeeded: 'bg-primary',
  skipped: 'bg-border-strong',
  running: 'animate-pulse bg-chart-4',
  failed: 'bg-danger',
}

/** One segment per pipeline step: a glanceable "how far along". Decoration; the text beside it says the same. */
function SegmentBar({ items }: { items: StepperItem[] }) {
  return (
    <div aria-hidden className="flex gap-1">
      {items.slice(0, STEP_COUNT).map((it) => (
        <span key={it.id} className={cn('h-1.5 flex-1 rounded-full', SEGMENT[it.status] ?? 'bg-border')} />
      ))}
    </div>
  )
}

/** Live progress of a running estimate: SSE-backed step list, elapsed time and connection state. */
export function ProgressTimeline({ estimateId }: { estimateId: string }) {
  const { estimate, status, mode, isLoading, error } = useEstimateEvents(estimateId)
  // "Reconnecting" once the stream has been live before; set during render, not in an effect.
  const [seenLive, setSeenLive] = useState(false)
  if (mode === 'live' && !seenLive) setSeenLive(true)
  const terminal = !!status && TERMINAL_STATUSES.includes(status)
  const now = useNow(!terminal)

  if (isLoading) return <Spinner label="Loading progress…" />
  if (error && !estimate) return <ErrorState title="Could not load progress" error={error} />

  const steps = estimate?.steps ?? []
  const start = earliestStart(steps, estimate?.created_at)
  const items = stepperItems(steps)
  const finished = items.filter((i) => i.status === 'succeeded' || i.status === 'skipped').length
  const current = items.find((i) => i.status === 'running')
  // Said once per change of step, not on every tick: the list itself is not a live region.
  const announcement = terminal
    ? ''
    : `${current ? `Now running: ${current.label}.` : 'Waiting for the next step.'} ${finished} of ${STEP_COUNT} steps done.`

  return (
    <section aria-labelledby="progress-h" className="space-y-4 rounded-lg border border-border bg-surface p-4 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="progress-h" tabIndex={-1} className="text-lg focus:outline-none">
          Progress
        </h2>
        <div className="flex flex-wrap items-center gap-2 text-sm text-fg-muted">
          {status && <StatusBadge status={status} />}
          <ConnectionIndicator mode={mode} reconnecting={seenLive} />
          {start != null && !terminal && (
            <span role="timer" className="inline-flex items-center gap-1" data-numeric>
              <Clock aria-hidden className="size-4" />
              Elapsed {formatElapsed(now - start)}
            </span>
          )}
        </div>
      </div>
      {!terminal && (
        <div className="space-y-2">
          <SegmentBar items={items} />
          <p className="text-sm text-fg">
            <span className="font-medium">
              {current ? `Step ${finished + 1} of ${STEP_COUNT}: ${current.label}` : `${finished} of ${STEP_COUNT} steps done`}
            </span>
            <span className="text-fg-muted"> · Estimates usually take several minutes. You can leave this page; the run continues.</span>
          </p>
        </div>
      )}
      {mode === 'polling' && !terminal && (
        <Callout tone="warning" role="status">
          Live updates are unavailable, so this page checks for progress every few seconds instead.
        </Callout>
      )}
      {mode === 'connecting' && seenLive && !terminal && (
        <Callout tone="warning" role="status">
          The live connection dropped. Reconnecting; progress may lag until it is back.
        </Callout>
      )}
      <p role="status" className="sr-only">
        {announcement}
      </p>
      <StepTimeline steps={steps} />
    </section>
  )
}
