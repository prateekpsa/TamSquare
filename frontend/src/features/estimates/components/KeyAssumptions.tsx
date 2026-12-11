import { useQuery } from '@tanstack/react-query'
import { getAssumptions } from '../../../api/results'
import { Button, Callout, Skeleton, Table, TBody, Td, Th, THead, Tr } from '../../../components/ui'
import { assumptionsKey } from '../hooks/useUpdateAssumption'
import { formatUnitRange, formatUnitValue } from './valueFormat'

/**
 * Read-only summary of the assumptions on the Overview tab. Shares the AssumptionEditor query,
 * so opening the Assumptions tab needs no second request. Names jump to the editor.
 */
export default function KeyAssumptions({ estimateId, onOpen }: { estimateId: string; onOpen: (id: string) => void }) {
  const q = useQuery({ queryKey: assumptionsKey(estimateId), queryFn: ({ signal }) => getAssumptions(estimateId, signal) })
  if (q.isPending)
    return (
      <section aria-labelledby="key-assumptions-h" className="space-y-3">
        <h2 id="key-assumptions-h" className="text-lg">
          Key assumptions
        </h2>
        <div role="status" className="space-y-2 rounded-lg border border-border bg-surface p-4">
          <span className="sr-only">Loading key assumptions…</span>
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-5" />
          ))}
        </div>
      </section>
    )
  if (q.isError)
    return (
      <section aria-labelledby="key-assumptions-h" className="space-y-3">
        <h2 id="key-assumptions-h" className="text-lg">
          Key assumptions
        </h2>
        <Callout
          tone="danger"
          role="alert"
          action={
            <Button variant="secondary" size="sm" onClick={() => void q.refetch()}>
              Try again
            </Button>
          }
        >
          Could not load the assumptions.
        </Callout>
      </section>
    )
  if (!q.data.length) return null
  return (
    <section aria-labelledby="key-assumptions-h" className="space-y-3">
      <h2 id="key-assumptions-h" className="text-lg">
        Key assumptions
      </h2>
      <Table caption="Assumptions behind the results" captionHidden>
        <THead>
          <tr>
            <Th>Assumption</Th>
            <Th numeric>Base</Th>
            <Th numeric>Low to high</Th>
          </tr>
        </THead>
        <TBody>
          {q.data.map((a) => {
            const spec = { unit: a.unit, currency: a.currency }
            return (
              <Tr key={a.id}>
                <Td>
                  <button
                    type="button"
                    className="rounded-sm text-left text-link underline underline-offset-2 hover:text-link-hover"
                    onClick={() => onOpen(a.id)}
                  >
                    {a.label}
                  </button>
                </Td>
                <Td numeric>{formatUnitValue(a.range.base, spec)}</Td>
                <Td numeric className="text-fg-muted">
                  {formatUnitRange(a.range.low, a.range.high, spec)}
                </Td>
              </Tr>
            )
          })}
        </TBody>
      </Table>
    </section>
  )
}
