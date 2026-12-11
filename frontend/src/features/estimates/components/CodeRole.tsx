import { Badge, type BadgeTone } from '../../../components/ui'

export interface CodeRoleInfo {
  role?: 'buyer' | 'seller' | null
  stage?: string | null
  counted?: boolean | null
  why?: string
}

const STAGE_LABEL: Record<string, string> = {
  producer: 'producer',
  distributor: 'distributor',
  retailer: 'retailer',
  service: 'service provider',
}

/** The badge text and tone for a proposed code, or null when the code mapper recorded no role (a code added by hand). */
export function roleLabel(info: CodeRoleInfo): { text: string; tone: BadgeTone } | null {
  if (info.role === 'buyer') return { text: 'Buyer', tone: 'info' }
  if (info.role !== 'seller') return null
  const stage = info.stage ? (STAGE_LABEL[info.stage] ?? info.stage) : null
  const text = stage ? `Seller · ${stage}` : 'Seller'
  return info.counted === false ? { text: `${text} · not counted`, tone: 'warning' } : { text, tone: 'success' }
}

/** Why the code was proposed: buyer or seller, the value-chain stage, and whether its revenue is counted. */
export function CodeRole(info: CodeRoleInfo) {
  const label = roleLabel(info)
  if (!label) return null
  return (
    <div className="mt-1 space-y-0.5">
      <Badge tone={label.tone}>{label.text}</Badge>
      {info.why && <p className="max-w-prose text-xs text-fg-muted">{info.why}</p>}
    </div>
  )
}
