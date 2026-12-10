import { AlertTriangle } from 'lucide-react'
import type { EstimateResult } from '../../../api/types'
import { formatMoney, formatRange } from '../../../lib/format'
import { GradeBadge } from './badges'

export default function ResultCards({ results }: { results: EstimateResult[] | null | undefined }) {
  if (!results?.length)
    return (
      <p role="status" className="rounded border border-dashed p-6 text-center text-gray-700">
        No results yet. They appear here when the estimate completes.
      </p>
    )
  return (
    <ul className="grid gap-4 sm:grid-cols-3" aria-label="Market size results">
      {results.map((r) => (
        <li key={r.measure} id={`result-${r.measure}`} tabIndex={-1} className="rounded-lg border bg-white p-4 shadow-sm focus:outline-2 focus:outline-blue-700">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold">
              {r.measure}
              {r.horizon_years ? <span className="ml-1 text-xs font-normal text-gray-600">({r.horizon_years}-year horizon)</span> : null}
            </h3>
            {r.grade && <GradeBadge grade={r.grade} />}
          </div>
          <p className="mt-2 text-2xl font-bold">{formatMoney(r.range.base, r.currency)}</p>
          <p className="text-sm text-gray-700">Range {formatRange(r.range, r.currency)}</p>
          {r.divergence_flag && (
            <p role="alert" className="mt-2 flex items-start gap-1 text-sm text-amber-900">
              <AlertTriangle aria-hidden className="mt-0.5 h-4 w-4 shrink-0" />
              Methods disagree{r.divergence_driver ? `, mainly because of ${r.divergence_driver}` : ''}.
            </p>
          )}
        </li>
      ))}
    </ul>
  )
}
