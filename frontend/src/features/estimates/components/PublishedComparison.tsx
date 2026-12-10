import { useState } from 'react'
import type { Estimate, EstimateResult } from '../../../api/types'
import { formatMoney } from '../../../lib/format'
import { usePermissions } from '../../../auth/usePermissions'
import PublishedFigureForm from '../../published/components/PublishedFigureForm'
import { TierBadge } from './badges'

type Comparison = NonNullable<Estimate['published_comparisons']>[number]

type Props = {
  comparisons: Comparison[] | null | undefined
  tam?: EstimateResult
  onOpenFact: (id: string) => void
}

export default function PublishedComparison({ comparisons, tam, onOpenFact }: Props) {
  const { isAdmin, roles } = usePermissions()
  const canAdd = isAdmin || roles.includes('analyst')
  const [adding, setAdding] = useState(false)
  return (
    <section aria-labelledby="pub-h" className="space-y-2">
      <div className="flex items-center justify-between">
        <h2 id="pub-h" className="text-lg font-semibold">Published figures</h2>
        {canAdd && (
          <button type="button" className="text-sm text-blue-800 underline" onClick={() => setAdding((v) => !v)} aria-expanded={adding}>
            {adding ? 'Close form' : 'Add a published figure'}
          </button>
        )}
      </div>
      {adding && <PublishedFigureForm onCreated={() => setAdding(false)} />}
      {!comparisons?.length ? (
        <p className="text-sm text-gray-700">No published figures to compare with.</p>
      ) : (
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b">
              <th scope="col" className="py-1">Publisher and title</th>
              <th scope="col">Value</th>
              <th scope="col">Tier</th>
              <th scope="col">Scope match</th>
            </tr>
          </thead>
          <tbody>
            {comparisons.map((c) => (
              <tr key={c.fact_id} className="border-b">
                <td className="py-1">
                  <button type="button" className="text-left text-blue-800 underline" onClick={() => onOpenFact(c.fact_id)}>
                    {c.publisher}: {c.title}
                  </button>
                </td>
                <td>{formatMoney(c.value, c.currency)}</td>
                <td><TierBadge tier={c.tier} /></td>
                <td>{c.scope_match}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {tam && comparisons?.length ? (
        <p className="text-xs text-gray-600">Our TAM base for comparison: {formatMoney(tam.range.base, tam.currency)}. Published figures may cover a different scope.</p>
      ) : null}
    </section>
  )
}
