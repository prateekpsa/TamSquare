import { keepPreviousData, useInfiniteQuery, useQuery, useQueryClient, type InfiniteData } from '@tanstack/react-query'
import { Inbox, Plus, Search, SearchX, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { listEstimates, type EstimateFilters } from '../../../api/estimates'
import { errorMessage } from '../../../api/client'
import type { EstimateListItem, EstimateStatus, ListEnvelope } from '../../../api/types'
import { usePermissions } from '../../../auth/usePermissions'
import { GradeBadge, Money, StatusBadge } from '../../../components/data'
import { PageHeader } from '../../../components/layout/PageHeader'
import {
  Button,
  buttonClass,
  Callout,
  cn,
  EmptyState,
  ErrorState,
  Input,
  Select,
  Skeleton,
  Switch,
  Table,
  TBody,
  Td,
  Th,
  THead,
  Tr,
} from '../../../components/ui'
import { ageHours, formatDate, timeAgo } from '../../../lib/format'
import { useIsWide } from '../../../lib/media'
import ConfidentialityBadge from '../components/ConfidentialityBadge'
import { estimateKeys } from '../queryKeys'

const STATUSES: EstimateStatus[] = ['queued', 'parsing', 'awaiting_confirmation', 'running', 'completed', 'failed', 'cancelled']

const STATUS_LABEL: Record<EstimateStatus, string> = {
  queued: 'Queued',
  parsing: 'Parsing',
  awaiting_confirmation: 'Needs confirmation',
  running: 'Running',
  completed: 'Completed',
  failed: 'Failed',
  cancelled: 'Cancelled',
}

/** Statuses where the backend is still working, so the list refreshes itself. */
const LIVE: ReadonlySet<EstimateStatus> = new Set(['queued', 'parsing', 'running'])
const POLL_MS = 8000
const SEARCH_DEBOUNCE_MS = 300
const SKELETON_ROWS = [0, 1, 2, 3, 4]

/** Sets a query param, or removes it when the value is empty. */
function set(p: URLSearchParams, key: string, value: string | undefined) {
  if (value) p.set(key, value)
  else p.delete(key)
}

const isStatus = (v: string | null): v is EstimateStatus => !!v && (STATUSES as string[]).includes(v)

// --- small helpers ---------------------------------------------------------------------------

/** Re-renders every `ms` so relative dates stay true without a refetch. */
function useNow(ms = 60_000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), ms)
    return () => clearInterval(t)
  }, [ms])
  return now
}

/** "2 days ago" for the last month; null for anything older (show the full date instead). */
function relativeDate(iso: string, now: number): string | null {
  return ageHours(iso, now) > 24 * 30 ? null : timeAgo(iso, now)
}

function LiveDot() {
  return (
    <span aria-hidden className="relative inline-flex size-2 shrink-0">
      <span className="absolute inline-flex size-full animate-ping rounded-full bg-info-fg opacity-60 motion-reduce:animate-none" />
      <span className="relative inline-flex size-2 rounded-full bg-info-fg" />
    </span>
  )
}

/** Status badge; a pulsing dot marks estimates the backend is still working on. */
function StatusCell({ status }: { status: EstimateStatus }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <StatusBadge status={status} />
      {LIVE.has(status) && (
        <>
          <LiveDot />
          <span className="sr-only">(updating live)</span>
        </>
      )}
    </span>
  )
}

function Headline({ e }: { e: EstimateListItem }) {
  if (!e.headline)
    return (
      <span className="text-fg-subtle">
        <span aria-hidden>—</span>
        <span className="sr-only">No result yet</span>
      </span>
    )
  return (
    <span className="inline-flex flex-col items-end gap-1">
      <Money value={e.headline.base} label={e.headline.measure} currency={e.headline.currency} className="font-semibold" />
      <GradeBadge grade={e.headline.grade} />
    </span>
  )
}

function Created({ iso, now, withAbsolute = false }: { iso: string; now: number; withAbsolute?: boolean }) {
  const rel = relativeDate(iso, now)
  return (
    <time dateTime={iso} title={formatDate(iso)} className="whitespace-nowrap text-fg-muted">
      {rel ?? formatDate(iso)}
      {rel && withAbsolute && <span className="block text-xs text-fg-subtle">{formatDate(iso)}</span>}
    </time>
  )
}

function TableHead() {
  return (
    <THead>
      <Tr>
        <Th>Question</Th>
        <Th numeric>Headline TAM</Th>
        <Th>Status</Th>
        <Th>Owner</Th>
        <Th>Created</Th>
      </Tr>
    </THead>
  )
}

function NewEstimateLink({ variant = 'primary' }: { variant?: 'primary' | 'secondary' }) {
  return (
    <Link to="/estimates/new" className={buttonClass({ variant })}>
      <Plus aria-hidden />
      New estimate
    </Link>
  )
}

function SkeletonList({ wide }: { wide: boolean }) {
  return (
    <div role="status">
      <span className="sr-only">Loading estimates…</span>
      {wide ? (
        <Table>
          <TableHead />
          <TBody>
            {SKELETON_ROWS.map((i) => (
              <Tr key={i}>
                <Td className="min-w-64">
                  <Skeleton className="w-80 max-w-full" />
                  <Skeleton className="mt-1.5 h-3 w-16" />
                </Td>
                <Td numeric>
                  <Skeleton className="ml-auto w-24" />
                </Td>
                <Td>
                  <Skeleton className="h-5 w-20" />
                </Td>
                <Td>
                  <Skeleton className="w-24" />
                </Td>
                <Td>
                  <Skeleton className="w-20" />
                </Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2">
          {SKELETON_ROWS.map((i) => (
            <li key={i} className="space-y-3 rounded-lg border border-border bg-surface p-4">
              <Skeleton className="w-full" />
              <Skeleton className="w-2/3" />
              <Skeleton className="h-5 w-24" />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

// --- page ------------------------------------------------------------------------------------

export default function EstimateListPage() {
  const { has } = usePermissions()
  const navigate = useNavigate()
  // The table needs room; below this width the list becomes cards.
  const wide = useIsWide('lg')
  const qc = useQueryClient()
  const now = useNow()
  const [params, setParams] = useSearchParams()

  // Filters live in the URL, so refresh, back and shared links keep them.
  const rawStatus = params.get('status')
  const status: EstimateStatus | '' = isStatus(rawStatus) ? rawStatus : ''
  const mine = params.get('mine') === 'true'
  const q = (params.get('q') ?? '').trim()

  const update = useCallback(
    (patch: { status?: EstimateStatus | ''; mine?: boolean; q?: string }) =>
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          if ('status' in patch) set(next, 'status', patch.status)
          if ('mine' in patch) set(next, 'mine', patch.mine ? 'true' : '')
          if ('q' in patch) set(next, 'q', patch.q)
          return next
        },
        { replace: true },
      ),
    [setParams],
  )

  // The box types freely; the URL (and so the query) follows after a pause.
  const [qInput, setQInput] = useState(q)
  const pushedQ = useRef(q)
  useEffect(() => {
    if (q !== pushedQ.current) {
      pushedQ.current = q
      setQInput(q) // the URL changed under us (back button, shared link)
    }
  }, [q])
  useEffect(() => {
    const next = qInput.trim()
    if (next === q) return
    const t = setTimeout(() => {
      pushedQ.current = next
      update({ q: next })
    }, SEARCH_DEBOUNCE_MS)
    return () => clearTimeout(t)
  }, [qInput, q, update])

  const filters = useMemo<EstimateFilters>(() => ({ status, mine, q }), [status, mine, q])
  const filtered = !!(status || mine || q)
  const clearFilters = () => {
    pushedQ.current = ''
    setQInput('')
    update({ status: '', mine: false, q: '' })
  }

  const query = useInfiniteQuery({
    queryKey: estimateKeys.list(filters),
    queryFn: ({ pageParam }) => listEstimates(filters, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    placeholderData: keepPreviousData,
  })
  const items = query.data?.pages.flatMap((p) => p.results) ?? []
  const hasLive = items.some((e) => LIVE.has(e.status))

  // While something is running only the first page is polled (an infinite query would refetch every
  // page that was loaded). Fresh rows are merged into the cached first page by id; the cursors stay as they were.
  const listKey = useMemo(() => estimateKeys.list(filters), [filters])
  const head = useQuery({
    queryKey: [...listKey, 'head'],
    queryFn: ({ signal }) => listEstimates(filters, null, signal),
    enabled: hasLive,
    refetchInterval: POLL_MS,
  })
  useEffect(() => {
    const fresh = head.data
    if (!fresh) return
    const byId = new Map(fresh.results.map((e) => [e.id, e]))
    qc.setQueryData<InfiniteData<ListEnvelope<EstimateListItem>, string | null>>(listKey, (old) => {
      if (!old?.pages.length) return old
      const [first, ...rest] = old.pages
      return { ...old, pages: [{ ...first, results: first.results.map((e) => byId.get(e.id) ?? e) }, ...rest] }
    })
  }, [head.data, qc, listKey])
  const stale = query.isPlaceholderData
  const showSkeleton = query.isPending || (stale && items.length === 0)
  const canCreate = has('estimate.create')

  const openRow = (e: MouseEvent<HTMLTableRowElement>, id: string) => {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    if ((e.target as HTMLElement).closest('a,button')) return // the link handles itself
    if (window.getSelection()?.toString()) return // the user is selecting text
    void navigate(`/estimates/${id}`)
  }

  const activeFilters = [
    q && `“${q}”`,
    status && STATUS_LABEL[status].toLowerCase(),
    mine && 'created by you',
  ].filter(Boolean)

  return (
    <div className="space-y-4">
      <PageHeader title="Estimates" actions={canCreate ? <NewEstimateLink /> : undefined} className="mb-2" />

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative w-full sm:w-72">
          <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-fg-subtle" />
          <Input
            type="search"
            aria-label="Search questions"
            placeholder="Search questions…"
            value={qInput}
            onChange={(e) => setQInput(e.target.value)}
            className="pl-9"
          />
        </div>
        <Select
          aria-label="Status"
          value={status}
          onChange={(e) => update({ status: isStatus(e.target.value) ? e.target.value : '' })}
          className="w-full sm:w-56"
        >
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </Select>
        <Switch checked={mine} onCheckedChange={(v) => update({ mine: v })} label="Mine only" />
      </div>

      <div className="flex min-h-8 flex-wrap items-center justify-between gap-x-4 gap-y-1 text-sm text-fg-muted">
        <p aria-live="polite" className="flex flex-wrap items-center gap-x-3 gap-y-1">
          {!showSkeleton && !query.isError && items.length > 0 && (
            <>
              <span>
                Showing {items.length} {items.length === 1 ? 'estimate' : 'estimates'}
                {items.length > 1 && ' · newest first'}
              </span>
              {hasLive && (
                <span className="inline-flex items-center gap-1.5 text-info-fg">
                  <LiveDot />
                  Updating live
                </span>
              )}
            </>
          )}
        </p>
        {filtered && (
          <Button variant="ghost" size="sm" onClick={clearFilters}>
            <X aria-hidden />
            Clear filters
          </Button>
        )}
      </div>

      {showSkeleton && !query.isError ? (
        <SkeletonList wide={wide} />
      ) : query.isError && items.length === 0 ? (
        <ErrorState title="Could not load estimates" error={query.error} onRetry={() => query.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          icon={filtered ? <SearchX /> : <Inbox />}
          title={filtered ? 'No estimates match these filters' : 'No estimates yet'}
          description={
            filtered
              ? `Nothing found for ${activeFilters.join(', ')}. Try a different search or clear the filters.`
              : 'Ask a market-sizing question to create the first one.'
          }
          action={
            filtered ? (
              <Button variant="secondary" onClick={clearFilters}>
                <X aria-hidden />
                Clear filters
              </Button>
            ) : canCreate ? (
              <NewEstimateLink />
            ) : undefined
          }
        />
      ) : (
        <div aria-busy={stale} className={cn('transition-opacity duration-(--motion-fast)', stale && 'opacity-60')}>
          {wide ? (
            <Table caption="Estimates" captionHidden>
              <TableHead />
              <TBody>
                {items.map((e) => (
                  // The link is the one tab stop and the keyboard path; the row click is a bigger target for the mouse.
                  <Tr key={e.id} interactive className="focus-within:bg-surface-muted" onClick={(ev) => openRow(ev, e.id)}>
                    <Td className="min-w-64">
                      <Link to={`/estimates/${e.id}`} title={e.question} className="line-clamp-2 font-medium text-link hover:text-link-hover">
                        {e.question}
                      </Link>
                      <div className="mt-1">
                        <ConfidentialityBadge value={e.confidentiality} />
                      </div>
                    </Td>
                    <Td numeric>
                      <Headline e={e} />
                    </Td>
                    <Td>
                      <StatusCell status={e.status} />
                    </Td>
                    <Td className="whitespace-nowrap">{e.created_by.display_name}</Td>
                    <Td>
                      <Created iso={e.created_at} now={now} withAbsolute />
                    </Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
          ) : (
            <ul aria-label="Estimates" className="grid gap-3 sm:grid-cols-2">
              {items.map((e) => (
                <li
                  key={e.id}
                  className="relative flex flex-col gap-3 rounded-lg border border-border bg-surface p-4 transition-colors duration-(--motion-fast) focus-within:bg-surface-muted hover:bg-surface-muted"
                >
                  <div>
                    {/* The link stretches over the whole card, so the card is one target and one tab stop. */}
                    <Link
                      to={`/estimates/${e.id}`}
                      title={e.question}
                      className="line-clamp-3 font-medium text-link after:absolute after:inset-0 after:rounded-lg hover:text-link-hover"
                    >
                      {e.question}
                    </Link>
                    <div className="mt-1">
                      <ConfidentialityBadge value={e.confidentiality} />
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <StatusCell status={e.status} />
                    {e.headline && <Headline e={e} />}
                  </div>
                  <p className="mt-auto flex flex-wrap items-center gap-x-2 text-xs text-fg-muted">
                    <span>{e.created_by.display_name}</span>
                    <span aria-hidden>·</span>
                    <Created iso={e.created_at} now={now} />
                  </p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {query.isError && items.length > 0 && (
        <Callout
          tone="danger"
          role="alert"
          title={query.isFetchNextPageError ? 'Could not load more estimates' : 'Could not refresh the list'}
          action={
            <Button
              variant="secondary"
              size="sm"
              onClick={() => (query.isFetchNextPageError ? query.fetchNextPage() : query.refetch())}
            >
              Try again
            </Button>
          }
        >
          {errorMessage(query.error)}
        </Callout>
      )}

      {query.hasNextPage && !query.isFetchNextPageError && (
        <div className="flex justify-center">
          <Button variant="secondary" loading={query.isFetchingNextPage} onClick={() => query.fetchNextPage()}>
            Load more
          </Button>
        </div>
      )}
    </div>
  )
}
