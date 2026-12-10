import type { EstimateStatus } from '../../../api/types'
import { Badge, type BadgeTone } from '../../../components/ui/Badge'

const MAP: Record<EstimateStatus, [string, BadgeTone]> = {
  queued: ['Queued', 'neutral'],
  parsing: ['Parsing', 'info'],
  awaiting_confirmation: ['Needs confirmation', 'warning'],
  running: ['Running', 'info'],
  completed: ['Completed', 'success'],
  failed: ['Failed', 'danger'],
  cancelled: ['Cancelled', 'neutral'],
}

export function StatusBadge({ status }: { status: EstimateStatus }) {
  const [label, tone] = MAP[status] ?? [status, 'neutral']
  return <Badge tone={tone}>{label}</Badge>
}

export function GradeBadge({ grade }: { grade: string }) {
  const tone: BadgeTone = grade === 'A' || grade === 'B' ? 'success' : grade === 'C' ? 'warning' : 'danger'
  return (
    <Badge tone={tone} title="Evidence grade">
      Grade {grade}
    </Badge>
  )
}
