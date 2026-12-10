import { useInfiniteQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { listEstimates, type EstimateFilters } from '../../../api/estimates'
import type { EstimateStatus } from '../../../api/types'
import { usePermissions } from '../../../auth/usePermissions'
import { Button } from '../../../components/ui/Button'
import { EmptyState } from '../../../components/ui/EmptyState'
import { ErrorState } from '../../../components/ui/ErrorState'
import { Spinner } from '../../../components/ui/Spinner'
import { formatDate, formatMoney } from '../../../lib/format'
import { GradeBadge, StatusBadge } from '../components/StatusBadge'
import { estimateKeys } from '../queryKeys'

const STATUSES: EstimateStatus[] = [
  'queued',
  'parsing',
  'awaiting_confirmation',
  'running',
  'completed',
  'failed',
  'cancelled',
]

export default function EstimateListPage() {
  const { has } = usePermissions()
  const [status, setStatus] = useState<EstimateStatus | ''>('')
  const [mine, setMine] = useState(false)
  const [qInput, setQInput] = useState('')
  const [q, setQ] = useState('')
  useEffect(() => {
    const t = setTimeout(() => setQ(qInput), 300)
    return () => clearTimeout(t)
  }, [qInput])

  const filters: EstimateFilters = { status, mine, q }
  const query = useInfiniteQuery({
    queryKey: estimateKeys.list(filters),
    queryFn: ({ pageParam }) => listEstimates(filters, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  })
  const items = query.data?.pages.flatMap((p) => p.results) ?? []
  const filtered = !!(status || mine || q)

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold tracking-tight">Estimates</h1>
        {has('estimate.create') && (
          <Link to="/estimates/new" className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700">
            New estimate
          </Link>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3 text-sm">
        <input
          type="search"
          aria-label="Search questions"
          placeholder="Search questions…"
          value={qInput}
          onChange={(e) => setQInput(e.target.value)}
          className="w-64 rounded-md border border-slate-300 px-3 py-1.5"
        />
        <select
          aria-label="Status"
          value={status}
          onChange={(e) => setStatus(e.target.value as EstimateStatus | '')}
          className="rounded-md border border-slate-300 px-2 py-1.5"
        >
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {s.replace('_', ' ')}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} />
          Mine only
        </label>
      </div>

      {query.isPending ? (
        <Spinner />
      ) : query.isError ? (
        <ErrorState title="Could not load estimates" error={query.error} onRetry={() => query.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          title={filtered ? 'No estimates match these filters' : 'No estimates yet'}
          description={filtered ? 'Try clearing the filters.' : 'Ask a market-sizing question to create the first one.'}
          action={
            !filtered && has('estimate.create') ? (
              <Link to="/estimates/new" className="text-sm font-medium text-slate-900 underline">
                New estimate
              </Link>
            ) : undefined
          }
        />
      ) : (
        <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
          {items.map((e) => (
            <li key={e.id}>
              <Link to={`/estimates/${e.id}`} className="flex items-center gap-4 p-4 hover:bg-slate-50">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">{e.question}</p>
                  <p className="text-xs text-slate-500">
                    {e.created_by.display_name} · {formatDate(e.created_at)} · {e.confidentiality}
                  </p>
                </div>
                {e.headline && (
                  <div className="text-right">
                    <p className="font-semibold tabular-nums">
                      {e.headline.measure} {formatMoney(e.headline.base, e.headline.currency)}
                    </p>
                    <GradeBadge grade={e.headline.grade} />
                  </div>
                )}
                <StatusBadge status={e.status} />
              </Link>
            </li>
          ))}
        </ul>
      )}

      {query.hasNextPage && (
        <div className="flex justify-center">
          <Button variant="secondary" loading={query.isFetchingNextPage} onClick={() => query.fetchNextPage()}>
            Load more
          </Button>
        </div>
      )}
    </div>
  )
}
