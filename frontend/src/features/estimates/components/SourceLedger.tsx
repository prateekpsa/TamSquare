import { useQueries, useQuery, type UseQueryResult } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, ArrowUpDown, BookOpen, ExternalLink } from 'lucide-react'
import { memo, useCallback, useMemo, useState, type ReactNode } from 'react'
import { getFact } from '../../../api/facts'
import { getMethodTree } from '../../../api/results'
import type { Fact } from '../../../api/types'
import { TierBadge } from '../../../components/data'
import { EmptyState, ErrorState, Field, Select, Skeleton, Table, TBody, Td, Th, THead, Tr, cn } from '../../../components/ui'
import { toDecimal } from '../../../lib/decimal'
import { useIsWide } from '../../../lib/media'
import { collectFactInputs, type FactInputRef } from './factInputs'
import { formatDay, formatUnitValue, humanize } from './valueFormat'

const DASH = '—'
/** "2,400,000 enterprises", "USD 1,250", "35%": the value with the unit the fact is recorded in. */
function valueText(value: string, fact?: Fact): string {
  if (!value) return DASH
  return formatUnitValue(value, { unit: fact?.unit, currency: fact?.currency })
}

type SortKey = 'order' | 'figure' | 'value' | 'tier' | 'released'
type Sort = { key: SortKey; dir: 'asc' | 'desc' }
const SORT_LABELS: Record<SortKey, string> = { order: 'Order used', figure: 'Figure', value: 'Value', tier: 'Tier', released: 'Release date' }

interface Row {
  f: FactInputRef
  fact?: Fact
  loading: boolean
  failed: boolean
}

const safeHref = (url: string | null | undefined) => (url && /^https?:\/\//i.test(url) ? url : null)

/** Where a figure is used: "TAM · Bottom up". */
const usedIn = (f: FactInputRef) => [...new Set(f.uses.map((u) => `${u.measure} · ${humanize(u.method)}`))].join(', ')

/** "USD", "percent", "count": what a fact's value is measured in; empty while the fact has not loaded. */
const unitKey = (fact?: Fact) => (fact ? (fact.currency ?? fact.unit ?? '') : '')

function compare(a: Row, b: Row, { key, dir }: Sort): number {
  const sign = dir === 'asc' ? 1 : -1
  // Rows without the value (still loading, or the fact has none) always sort last.
  const last = (x: boolean, y: boolean) => (x === y ? 0 : x ? 1 : -1)
  switch (key) {
    case 'figure':
      return sign * a.f.label.localeCompare(b.f.label)
    case 'tier':
      return sign * String(a.f.tier ?? '').localeCompare(String(b.f.tier ?? ''))
    case 'value': {
      // Amounts in different units cannot be compared: group by unit, then order by value within a group.
      const x = toDecimal(a.f.value)
      const y = toDecimal(b.f.value)
      const ua = unitKey(a.fact)
      const ub = unitKey(b.fact)
      return last(!x, !y) || last(!ua, !ub) || ua.localeCompare(ub) || (x && y ? sign * x.cmp(y) : 0)
    }
    case 'released': {
      const x = a.fact?.release_date
      const y = b.fact?.release_date
      return last(!x, !y) || (x && y ? sign * x.localeCompare(y) : 0)
    }
    default:
      return 0
  }
}

function SortHeader({ label, k, sort, onSort, numeric }: { label: string; k: SortKey; sort: Sort; onSort: (k: SortKey) => void; numeric?: boolean }) {
  const active = sort.key === k
  const Icon = !active ? ArrowUpDown : sort.dir === 'asc' ? ArrowUp : ArrowDown
  return (
    <Th numeric={numeric} aria-sort={active ? (sort.dir === 'asc' ? 'ascending' : 'descending') : undefined}>
      <button
        type="button"
        onClick={() => onSort(k)}
        className="inline-flex items-center gap-1 rounded-sm font-semibold focus-visible:outline-table-header-fg"
      >
        {label}
        <Icon aria-hidden className={cn('size-3.5 shrink-0', !active && 'opacity-60')} />
      </button>
    </Th>
  )
}

const FigureButton = memo(function FigureButton({ f, onOpenFact }: { f: FactInputRef; onOpenFact: (id: string) => void }) {
  return (
    <button
      type="button"
      className="rounded-sm text-left text-link underline underline-offset-2 hover:text-link-hover"
      onClick={() => onOpenFact(f.id)}
    >
      {f.label}
    </button>
  )
})

function SourceCell({ row }: { row: Row }) {
  if (row.loading) return <Skeleton className="h-4 w-16" />
  if (!row.fact) return <span className="text-fg-subtle">{row.failed ? 'Unavailable' : DASH}</span>
  const name = row.fact.source.publisher || row.fact.source.name
  const href = safeHref(row.fact.source_url)
  if (!name) return <>{DASH}</>
  return href ? (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-baseline gap-1 rounded-sm text-link underline underline-offset-2 hover:text-link-hover"
    >
      {name}
      <ExternalLink aria-hidden className="size-3 shrink-0 self-center" />
      <span className="sr-only">(opens in a new tab)</span>
    </a>
  ) : (
    <>{name}</>
  )
}

const LedgerRow = memo(function LedgerRow({ row, onOpenFact }: { row: Row; onOpenFact: (id: string) => void }) {
  const cell = (text: ReactNode) => (row.loading ? <Skeleton className="h-4 w-16" /> : text || DASH)
  return (
    <Tr>
      <Td>
        <FigureButton f={row.f} onOpenFact={onOpenFact} />
        <p className="mt-0.5 text-xs text-fg-subtle">Used in {usedIn(row.f)}</p>
      </Td>
      {/* Fixed minimum width: the unit arrives with the fact, and the column must not move when it does. */}
      <Td numeric className="min-w-40">
        {row.loading ? <Skeleton className="ml-auto h-4 w-24" /> : valueText(row.f.value, row.fact)}
      </Td>
      <Td>{row.f.tier ? <TierBadge tier={row.f.tier} /> : DASH}</Td>
      <Td>{cell(row.fact?.period?.label)}</Td>
      <Td className="whitespace-nowrap">{cell(row.fact ? formatDay(row.fact.release_date) : DASH)}</Td>
      <Td>
        <SourceCell row={row} />
      </Td>
      <Td>{cell(row.fact?.source.licence_name)}</Td>
    </Tr>
  )
})

const LedgerCard = memo(function LedgerCard({ row, onOpenFact }: { row: Row; onOpenFact: (id: string) => void }) {
  const cell = (text: ReactNode) => (row.loading ? <Skeleton className="h-4 w-16" /> : text || DASH)
  return (
    <li className="rounded-lg border border-border bg-surface p-4 shadow-xs">
      <div className="flex items-start justify-between gap-3">
        <FigureButton f={row.f} onOpenFact={onOpenFact} />
        {row.f.tier && <TierBadge tier={row.f.tier} />}
      </div>
      <p data-numeric className="mt-1 min-h-6 text-base font-semibold text-fg">
        {row.loading ? <Skeleton className="h-5 w-28" /> : valueText(row.f.value, row.fact)}
      </p>
      <p className="text-xs text-fg-subtle">Used in {usedIn(row.f)}</p>
      <dl className="mt-3 grid grid-cols-3 gap-x-4 gap-y-1 text-sm">
        <dt className="text-fg-muted">Period</dt>
        <dd className="col-span-2">{cell(row.fact?.period?.label)}</dd>
        <dt className="text-fg-muted">Released</dt>
        <dd className="col-span-2">{cell(row.fact ? formatDay(row.fact.release_date) : DASH)}</dd>
        <dt className="text-fg-muted">Source</dt>
        <dd className="col-span-2">
          <SourceCell row={row} />
        </dd>
        <dt className="text-fg-muted">Licence</dt>
        <dd className="col-span-2">{cell(row.fact?.source.licence_name)}</dd>
      </dl>
    </li>
  )
})

type FactState = { fact?: Fact; loading: boolean; failed: boolean }

/** The skeleton of the ledger while the method tree loads: the same table on wide screens, cards on narrow ones. */
function LedgerSkeleton() {
  return (
    <div role="status" className="space-y-2 rounded-lg border border-border bg-surface p-4">
      <span className="sr-only">Loading sources…</span>
      <Skeleton className="h-9 rounded-md" />
      {[0, 1, 2, 3].map((i) => (
        <Skeleton key={i} className="h-10" />
      ))}
    </div>
  )
}

/**
 * Every fact input in the method tree with its provenance (period, release, source, licence).
 * Uses the method-tree query MethodTree uses and the per-fact query FactDrawer uses, so no new endpoint.
 */
export default function SourceLedger({
  estimateId,
  revision,
  onOpenFact,
}: {
  estimateId: string
  revision?: number
  onOpenFact: (id: string) => void
}) {
  const wide = useIsWide('md')
  const tree = useQuery({
    queryKey: ['method-tree', estimateId, revision],
    queryFn: ({ signal }) => getMethodTree(estimateId, revision, signal),
  })
  const inputs = useMemo(() => (tree.data ? collectFactInputs(tree.data) : []), [tree.data])
  // `combine` keeps the result referentially stable while no fact has changed, so rows are not rebuilt on every render.
  const combine = useCallback(
    (results: UseQueryResult<Fact>[]): FactState[] => results.map((r) => ({ fact: r.data, loading: r.isPending, failed: r.isError })),
    [],
  )
  const states = useQueries({
    queries: inputs.map((f) => ({
      queryKey: ['fact', f.id],
      queryFn: ({ signal }: { signal: AbortSignal }) => getFact(f.id, signal),
      staleTime: 5 * 60_000,
    })),
    combine,
  })
  const [sort, setSort] = useState<Sort>({ key: 'order', dir: 'asc' })
  const onSort = useCallback(
    (key: SortKey) => setSort((s) => (s.key === key ? { key, dir: s.dir === 'asc' ? 'desc' : 'asc' } : { key, dir: 'asc' })),
    [],
  )

  const rows = useMemo<Row[]>(() => inputs.map((f, i) => ({ f, ...(states[i] ?? { loading: true, failed: false }) })), [inputs, states])
  const sorted = useMemo(() => (sort.key === 'order' ? rows : [...rows].sort((a, b) => compare(a, b, sort))), [rows, sort])
  const tierCounts = useMemo(
    () => [...rows.reduce((m, r) => m.set(r.f.tier, (m.get(r.f.tier) ?? 0) + 1), new Map<string, number>())].sort(([a], [b]) => a.localeCompare(b)),
    [rows],
  )

  return (
    <section aria-labelledby="sources-h" className="space-y-3">
      <h2 id="sources-h" className="text-lg">
        Sources
      </h2>
      <p className="max-w-prose text-sm text-fg-muted">
        Every figure the calculation uses, with where it came from. Open a figure to see its full provenance and snapshot.
      </p>
      {tree.isPending ? (
        <LedgerSkeleton />
      ) : tree.isError ? (
        <ErrorState title="Could not load the sources" error={tree.error} onRetry={() => void tree.refetch()} />
      ) : !inputs.length ? (
        <EmptyState icon={<BookOpen />} title="No sourced figures" description="This calculation uses no fact inputs." />
      ) : (
        <>
          <div className="flex flex-wrap items-end justify-between gap-3">
            <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-fg-muted">
              <span>
                {inputs.length} {inputs.length === 1 ? 'figure' : 'figures'}
              </span>
              {tierCounts.map(([tier, n]) => (
                <span key={tier} className="inline-flex items-center gap-1">
                  <TierBadge tier={tier} />
                  <span aria-hidden>×{n}</span>
                  <span className="sr-only">{n} figures</span>
                </span>
              ))}
            </p>
            {!wide && (
              <Field id="ledger-sort" label="Sort by" className="w-44">
                <Select value={sort.key} onChange={(e) => setSort({ key: e.target.value as SortKey, dir: 'asc' })}>
                  {(Object.keys(SORT_LABELS) as SortKey[]).map((k) => (
                    <option key={k} value={k}>
                      {SORT_LABELS[k]}
                    </option>
                  ))}
                </Select>
              </Field>
            )}
          </div>
          <p role="status" className="sr-only">
            {sort.key === 'order' ? 'Sorted in the order the calculation uses them.' : `Sorted by ${SORT_LABELS[sort.key]}, ${sort.dir === 'asc' ? 'ascending' : 'descending'}.`}
          </p>
          {wide ? (
            <Table caption="Source ledger: figures used in the calculation" captionHidden>
              <THead>
                <tr>
                  <SortHeader label="Figure" k="figure" sort={sort} onSort={onSort} />
                  <SortHeader label="Value" k="value" sort={sort} onSort={onSort} numeric />
                  <SortHeader label="Tier" k="tier" sort={sort} onSort={onSort} />
                  <Th>Period</Th>
                  <SortHeader label="Release date" k="released" sort={sort} onSort={onSort} />
                  <Th>Source</Th>
                  <Th>Licence</Th>
                </tr>
              </THead>
              <TBody>
                {sorted.map((row) => (
                  <LedgerRow key={row.f.id} row={row} onOpenFact={onOpenFact} />
                ))}
              </TBody>
            </Table>
          ) : (
            <ul className="space-y-3">
              {sorted.map((row) => (
                <LedgerCard key={row.f.id} row={row} onOpenFact={onOpenFact} />
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  )
}
