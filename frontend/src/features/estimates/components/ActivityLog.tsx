import type { EstimateStep } from '../../../api/types'
import { Badge, type BadgeTone, EmptyState, Table, TBody, Td, Th, THead, Tr } from '../../../components/ui'
import { formatDate, formatDuration } from '../../../lib/format'
import { stepLabel, summariseDetail } from './steps'

const STATUS: Record<string, [string, BadgeTone]> = {
  pending: ['Not started', 'neutral'],
  running: ['Running', 'info'],
  succeeded: ['Done', 'success'],
  failed: ['Failed', 'danger'],
  skipped: ['Skipped', 'neutral'],
}

function duration(s: EstimateStep): string {
  const a = s.started_at ? Date.parse(s.started_at) : NaN
  const b = s.finished_at ? Date.parse(s.finished_at) : NaN
  return Number.isNaN(a) || Number.isNaN(b) ? '—' : formatDuration(b - a)
}

/** The run's step log: what each pipeline step did and when. */
export default function ActivityLog({ steps }: { steps: EstimateStep[] | null | undefined }) {
  return (
    <section aria-labelledby="activity-h" className="space-y-3">
      <h2 id="activity-h" className="text-lg">
        Activity
      </h2>
      {!steps?.length ? (
        <EmptyState title="No activity recorded" />
      ) : (
        <Table caption="Pipeline step log" captionHidden>
          <THead>
            <tr>
              <Th>Step</Th>
              <Th>Status</Th>
              <Th>Started</Th>
              <Th>Finished</Th>
              <Th numeric>Took</Th>
              <Th>Detail</Th>
            </tr>
          </THead>
          <TBody>
            {steps.map((s, i) => {
              const [label, tone] = STATUS[s.status] ?? [s.status, 'neutral' as BadgeTone]
              return (
                <Tr key={`${s.step}-${i}`}>
                  <Td className="font-medium">{stepLabel(s.step)}</Td>
                  <Td>
                    <Badge tone={tone}>{label}</Badge>
                  </Td>
                  <Td className="whitespace-nowrap">{s.started_at ? formatDate(s.started_at) : '—'}</Td>
                  <Td className="whitespace-nowrap">{s.finished_at ? formatDate(s.finished_at) : '—'}</Td>
                  <Td numeric className="whitespace-nowrap">
                    {duration(s)}
                  </Td>
                  <Td className={s.status === 'failed' ? 'text-danger-fg' : 'text-fg-muted'}>{summariseDetail(s.detail) || '—'}</Td>
                </Tr>
              )
            })}
          </TBody>
        </Table>
      )}
    </section>
  )
}
