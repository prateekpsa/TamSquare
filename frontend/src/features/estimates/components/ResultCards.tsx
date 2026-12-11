import type { EstimateResult } from '../../../api/types'
import { MetricCard } from '../../../components/data'
import { EmptyState } from '../../../components/ui'

/** TAM, SAM and SOM headline cards under an h2 "Results". Cards take focus from narrative links. */
export default function ResultCards({ results }: { results: EstimateResult[] | null | undefined }) {
  return (
    <section aria-labelledby="results-h" className="space-y-3">
      <h2 id="results-h" tabIndex={-1} className="scroll-mt-topbar-tabs text-lg focus:outline-none">
        Results
      </h2>
      {!results?.length ? (
        <div role="status">
          <EmptyState title="No results yet." description="They appear here when the estimate completes." />
        </div>
      ) : (
        <ul className="grid gap-4 md:grid-cols-3" aria-label="Market size results">
          {results.map((r) => (
            <li key={r.measure} className="flex">
              <MetricCard
                id={`result-${r.measure}`}
                tabIndex={-1}
                className="flex-1 scroll-mt-topbar-tabs focus:outline-2 focus:outline-focus"
                title={r.measure}
                titleAs="h3"
                range={r.range}
                currency={r.currency}
                grade={r.grade}
                horizon={r.horizon_years ? `${r.horizon_years}-year horizon` : undefined}
                divergence={r.divergence_flag ? { driver: r.divergence_driver } : null}
              />
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
