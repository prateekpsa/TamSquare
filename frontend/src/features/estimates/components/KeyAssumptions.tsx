import { useQuery } from '@tanstack/react-query'
import { getAssumptions } from '../../../api/results'
import { formatNumber } from '../../../lib/decimal'
import { Table, TBody, Td, Th, THead, Tr } from '../../../components/ui'
import { assumptionsKey } from '../hooks/useUpdateAssumption'

/** Grouped, no trailing zeros: "1200000.000000" → "1,200,000", "0.350000" → "0.35". */
const trim = (v: string) => {
  const n = formatNumber(v, 4)
  return n.includes('.') ? n.replace(/\.?0+$/, '') : n
}
const withUnit = (v: string, unit: string) => (unit === 'percent' ? `${trim(v)}%` : unit ? `${trim(v)} ${unit}` : trim(v))
/** "25–50%": the unit is said once at the end for percentages. */
const spanOf = (low: string, high: string, unit: string) =>
  unit === 'percent' ? `${trim(low)}–${trim(high)}%` : `${withUnit(low, unit)}–${withUnit(high, unit)}`

/**
 * Read-only summary of the assumptions on the Overview tab. Shares the AssumptionEditor query,
 * so opening the Assumptions tab needs no second request. Names jump to the editor.
 */
export default function KeyAssumptions({ estimateId, onOpen }: { estimateId: string; onOpen: (id: string) => void }) {
  const q = useQuery({ queryKey: assumptionsKey(estimateId), queryFn: ({ signal }) => getAssumptions(estimateId, signal) })
  if (!q.data?.length) return null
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
          {q.data.map((a) => (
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
              <Td numeric>{withUnit(a.range.base, a.unit)}</Td>
              <Td numeric className="text-fg-muted">
                {spanOf(a.range.low, a.range.high, a.unit)}
              </Td>
            </Tr>
          ))}
        </TBody>
      </Table>
    </section>
  )
}
