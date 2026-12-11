import type { EstimateStatus } from '../../api/types'
import { Badge, type BadgeTone } from '../ui/Badge'

const MAP: Record<EstimateStatus, [string, BadgeTone]> = {
  queued: ['Queued', 'neutral'],
  parsing: ['Parsing', 'info'],
  awaiting_confirmation: ['Needs confirmation', 'warning'],
  running: ['Running', 'info'],
  completed: ['Completed', 'success'],
  failed: ['Failed', 'danger'],
  cancelled: ['Cancelled', 'neutral'],
}

/** Estimate run status. The label carries the meaning; colour only reinforces it. */
export function StatusBadge({ status, className }: { status: EstimateStatus; className?: string }) {
  const [label, tone] = MAP[status] ?? [status, 'neutral']
  return (
    <Badge tone={tone} className={className}>
      {label}
    </Badge>
  )
}
