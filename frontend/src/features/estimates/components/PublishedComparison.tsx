import { FileSearch, Plus } from 'lucide-react'
import { useState } from 'react'
import type { Estimate, EstimateResult } from '../../../api/types'
import { usePermissions } from '../../../auth/usePermissions'
import { toDecimal } from '../../../lib/decimal'
import { Money, TierBadge } from '../../../components/data'
import { Badge, Button, EmptyState, Table, TBody, Td, Th, THead, Tr } from '../../../components/ui'
import PublishedFigureForm from '../../published/components/PublishedFigureForm'
import { humanize } from './valueFormat'

type Comparison = NonNullable<Estimate['published_comparisons']>[number]

/** "+8% vs our TAM" for a published value, or null when it cannot be compared (other currency, no base). */
function versusTam(value: string, currency: string, tam?: EstimateResult): string | null {
  if (!tam || tam.currency !== currency) return null
  const v = toDecimal(value)
  const base = toDecimal(tam.range.base)
  if (!v || !base || base.isZero()) return null
  const pct = v.sub(base).div(base).mul(100).toDecimalPlaces(0)
  return `${pct.isZero() ? '' : pct.isPositive() ? '+' : '−'}${pct.abs().toString()}% vs our TAM`
}

/** How closely a published figure's scope matches ours, in words. */
const SCOPE: Record<string, string> = { full: 'Same scope', partial: 'Partly the same scope', none: 'Different scope' }
const scopeLabel = (match: string | null | undefined) => (match ? (SCOPE[match] ?? humanize(match)) : 'Not assessed')

type Props = {
  /** The estimate on screen: adding a figure refreshes it so the new row appears. */
  estimateId: string
  comparisons: Comparison[] | null | undefined
  tam?: EstimateResult
  onOpenFact: (id: string) => void
}

/** Published market figures next to our TAM. Tier D figures are a cross-check only, never an input. */
export default function PublishedComparison({ estimateId, comparisons, tam, onOpenFact }: Props) {
  const { isAdmin, roles } = usePermissions()
  const canAdd = isAdmin || roles.includes('analyst')
  const [adding, setAdding] = useState(false)
  return (
    <section aria-labelledby="pub-h" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="pub-h" className="text-lg">
          Published figures
        </h2>
        {canAdd && (
          <Button variant="secondary" size="sm" onClick={() => setAdding(true)}>
            <Plus aria-hidden />
            Add a published figure
          </Button>
        )}
      </div>
      {canAdd && <PublishedFigureForm estimateId={estimateId} open={adding} onOpenChange={setAdding} onCreated={() => setAdding(false)} />}
      {!comparisons?.length ? (
        <EmptyState
          icon={<FileSearch />}
          title="No published figures yet"
          description={canAdd ? 'Add a figure from a published report to compare it with this estimate.' : 'Nothing from published reports has been added to compare with this estimate.'}
        />
      ) : (
        <Table caption="Published figures compared with this estimate" captionHidden>
          <THead>
            <tr>
              <Th>Publisher and title</Th>
              <Th numeric>Value</Th>
              <Th>Tier</Th>
              <Th>Scope match</Th>
            </tr>
          </THead>
          <TBody>
            {comparisons.map((c) => {
              const versus = versusTam(c.value, c.currency, tam)
              return (
                <Tr key={c.fact_id}>
                  <Td>
                    <button
                      type="button"
                      className="rounded-sm text-left text-link underline underline-offset-2 hover:text-link-hover"
                      onClick={() => onOpenFact(c.fact_id)}
                    >
                      {[c.publisher, c.title].filter(Boolean).join(': ') || 'Published figure'}
                    </button>
                  </Td>
                  <Td numeric>
                    <Money value={c.value} currency={c.currency} />
                    {versus && <span className="block text-xs text-fg-muted">{versus}</span>}
                  </Td>
                  <Td>
                    <span className="inline-flex flex-wrap items-center gap-2">
                      <TierBadge tier={c.tier} />
                      {c.tier === 'D' && <Badge tone="neutral">Cross-check only</Badge>}
                    </span>
                  </Td>
                  <Td>{scopeLabel(c.scope_match)}</Td>
                </Tr>
              )
            })}
          </TBody>
        </Table>
      )}
      {tam && comparisons?.length ? (
        <p className="text-xs text-fg-muted">
          Our TAM base for comparison: <Money value={tam.range.base} currency={tam.currency} />. Published figures may cover a
          different scope.
        </p>
      ) : null}
    </section>
  )
}
