import type { Confidentiality } from '../../../api/types'
import { Badge, type BadgeTone } from '../../../components/ui'

const LEVELS: Record<Confidentiality, { label: string; tone: BadgeTone; title: string }> = {
  public: { label: 'Public', tone: 'neutral', title: 'Everyone in your organisation can view this estimate.' },
  internal: { label: 'Internal', tone: 'info', title: 'Everyone in your organisation can view this estimate.' },
  confidential: { label: 'Confidential', tone: 'warning', title: 'Only the owner and admins can view this estimate.' },
}

/** Who may see an estimate: the same badge on the list and on the detail page. */
export default function ConfidentialityBadge({ value }: { value: Confidentiality | string }) {
  const level = LEVELS[value as Confidentiality]
  if (!level) return <Badge>{value}</Badge>
  return (
    <Badge tone={level.tone} title={level.title}>
      {level.label}
    </Badge>
  )
}
