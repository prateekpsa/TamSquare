import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ArrowDown, ArrowUp, ArrowUpDown, CheckCircle2, CircleHelp, Database, ExternalLink, Search, XCircle } from 'lucide-react'
import { useMemo, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { listSources, setSourceEnabled, type Source } from '../../../api/sources'
import { usePermissions } from '../../../auth/usePermissions'
import { TierBadge, tierExplanation } from '../../../components/data'
import { PageHeader } from '../../../components/layout/PageHeader'
import {
  Badge,
  Button,
  Callout,
  cn,
  ConfirmDialog,
  EmptyState,
  ErrorState,
  Field,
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
  type BadgeTone,
} from '../../../components/ui'
import { formatDate } from '../../../lib/format'
import { ageHours, timeAgo, useIsWide } from '../../admin/lib'

const STALE_HOURS = 48
const ADMIN_ONLY = 'Only administrators can enable or disable sources.'

const HEALTH: Record<string, { label: string; tone: BadgeTone; icon: ReactNode; rank: number }> = {
  down: { label: 'Down', tone: 'danger', icon: <XCircle aria-hidden />, rank: 0 },
  degraded: { label: 'Degraded', tone: 'warning', icon: <AlertTriangle aria-hidden />, rank: 1 },
  unchecked: { label: 'Not checked', tone: 'neutral', icon: <CircleHelp aria-hidden />, rank: 2 },
  ok: { label: 'OK', tone: 'success', icon: <CheckCircle2 aria-hidden />, rank: 3 },
}
const healthOf = (s: Source) => HEALTH[s.health ?? 'unchecked'] ?? HEALTH.unchecked
const isStale = (s: Source) => !!s.last_health_check_at && ageHours(s.last_health_check_at) > STALE_HOURS

type SortKey = 'name' | 'publisher' | 'tier' | 'health' | 'status'
type Sort = { key: SortKey; dir: 'asc' | 'desc' }
const SORT_LABEL: Record<SortKey, string> = { name: 'Source', publisher: 'Publisher', tier: 'Default tier', health: 'Health', status: 'Status' }

const compare = (a: Source, b: Source, key: SortKey): number => {
  switch (key) {
    case 'publisher': return a.publisher.localeCompare(b.publisher)
    case 'tier': return a.default_tier.localeCompare(b.default_tier)
    case 'health': return healthOf(a).rank - healthOf(b).rank
    case 'status': return Number(b.enabled) - Number(a.enabled) // enabled first when ascending
    default: return a.name.localeCompare(b.name)
  }
}

/** Health as an icon-and-text pill, so colour is never the only signal. */
function HealthPill({ s }: { s: Source }) {
  const h = healthOf(s)
  return <Badge tone={h.tone}>{h.icon}{h.label}</Badge>
}

/** "checked 3 hours ago", full date on hover, with a warning when the check is old. */
function Checked({ s }: { s: Source }) {
  if (!s.last_health_check_at) return <span className="block text-xs text-fg-subtle">No health check yet</span>
  const stale = isStale(s)
  return (
    <span className={cn('flex items-center gap-1 text-xs', stale ? 'font-medium text-warning-fg' : 'text-fg-subtle')}>
      {stale && <AlertTriangle aria-hidden className="size-3 shrink-0" />}
      <time dateTime={s.last_health_check_at} title={formatDate(s.last_health_check_at)}>
        checked {timeAgo(s.last_health_check_at)}
      </time>
      {stale && <span>(out of date)</span>}
    </span>
  )
}

function Licence({ s }: { s: Source }) {
  return (
    <div className="min-w-0">
      {s.licence_url ? (
        <a href={s.licence_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-link hover:underline">
          {s.licence_name}
          <ExternalLink aria-hidden className="size-3" />
          <span className="sr-only">(opens in a new tab)</span>
        </a>
      ) : (
        <span>{s.licence_name}</span>
      )}
      {s.attribution_text && <p className="mt-0.5 max-w-64 text-xs text-fg-subtle">{s.attribution_text}</p>}
    </div>
  )
}

function SortHeader({ k, sort, onSort }: { k: SortKey; sort: Sort; onSort: (k: SortKey) => void }) {
  const active = sort.key === k
  const Icon = !active ? ArrowUpDown : sort.dir === 'asc' ? ArrowUp : ArrowDown
  return (
    <Th aria-sort={active ? (sort.dir === 'asc' ? 'ascending' : 'descending') : undefined}>
      <button
        type="button"
        onClick={() => onSort(k)}
        className="-mx-1 inline-flex items-center gap-1 rounded-sm px-1 font-semibold hover:underline focus-visible:outline-fg-inverse"
      >
        {SORT_LABEL[k]}
        <Icon aria-hidden className={cn('size-3.5', !active && 'opacity-60')} />
      </button>
    </Th>
  )
}

function SourcesSkeleton() {
  return (
    <div role="status" className="space-y-px overflow-hidden rounded-md border border-border bg-surface">
      <span className="sr-only">Loading sources…</span>
      <div className="h-10 bg-table-header" />
      {Array.from({ length: 5 }, (_, i) => (
        <div key={i} className="flex items-center gap-6 border-b border-border px-3 py-4 last:border-b-0">
          <Skeleton className="h-4 w-40" />
          <Skeleton className="hidden h-4 w-24 sm:block" />
          <Skeleton className="h-5 w-14" />
          <Skeleton className="hidden h-5 w-20 md:block" />
          <Skeleton className="ml-auto h-5 w-9" />
        </div>
      ))}
    </div>
  )
}

export default function SourcesPage() {
  const { isAdmin } = usePermissions()
  const wide = useIsWide()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['sources'], queryFn: ({ signal }) => listSources(signal) })
  const [confirm, setConfirm] = useState<Source | null>(null)
  const [search, setSearch] = useState('')
  const [tier, setTier] = useState('')
  const [health, setHealth] = useState('')
  const [status, setStatus] = useState('')
  const [sort, setSort] = useState<Sort>({ key: 'name', dir: 'asc' })

  // Optimistic: flip the switch at once, roll back and say so if the server refuses.
  const m = useMutation({
    mutationFn: (s: Source) => setSourceEnabled(s.slug, !s.enabled),
    onMutate: async (s) => {
      await qc.cancelQueries({ queryKey: ['sources'] })
      const previous = qc.getQueryData<Source[]>(['sources'])
      qc.setQueryData<Source[]>(['sources'], (list) => list?.map((x) => (x.slug === s.slug ? { ...x, enabled: !s.enabled } : x)))
      return { previous }
    },
    onError: (e: Error, s, ctx) => {
      qc.setQueryData(['sources'], ctx?.previous)
      toast.error(`Could not ${s.enabled ? 'disable' : 'enable'} ${s.name}. ${e.message || 'Try again.'}`.trim())
    },
    onSuccess: (_d, s) => toast.success(`${s.name} ${s.enabled ? 'disabled' : 'enabled'}.`),
    onSettled: () => void qc.invalidateQueries({ queryKey: ['sources'] }),
  })
  const pendingSlug = m.isPending ? m.variables?.slug : undefined
  const toggle = (s: Source) => (s.enabled ? setConfirm(s) : m.mutate(s)) // disabling changes new estimates: confirm

  const all = q.data
  const rows = useMemo(() => {
    const term = search.trim().toLowerCase()
    const out = (all ?? []).filter(
      (s) =>
        (!term || [s.name, s.publisher, s.slug, s.licence_name].some((v) => v.toLowerCase().includes(term))) &&
        (!tier || s.default_tier === tier) &&
        (!health || (s.health ?? 'unchecked') === health) &&
        (!status || (status === 'enabled') === s.enabled),
    )
    const dir = sort.dir === 'asc' ? 1 : -1
    return out.sort((a, b) => dir * compare(a, b, sort.key) || a.name.localeCompare(b.name))
  }, [all, search, tier, health, status, sort])

  const filtering = !!(search.trim() || tier || health || status)
  const clear = () => { setSearch(''); setTier(''); setHealth(''); setStatus('') }
  const onSort = (key: SortKey) => setSort((s) => (s.key === key ? { key, dir: s.dir === 'asc' ? 'desc' : 'asc' } : { key, dir: 'asc' }))
  const staleCount = (all ?? []).filter((s) => s.enabled && isStale(s)).length
  const downCount = (all ?? []).filter((s) => s.enabled && s.health === 'down').length

  const control = (s: Source) =>
    isAdmin ? (
      <span className="inline-flex items-center gap-2" aria-busy={pendingSlug === s.slug || undefined}>
        <Switch checked={s.enabled} onCheckedChange={() => toggle(s)} disabled={pendingSlug === s.slug} aria-label={`Enable ${s.name}`} />
        <span aria-hidden className="w-16 text-sm text-fg-muted">{s.enabled ? 'Enabled' : 'Disabled'}</span>
      </span>
    ) : (
      <Badge tone={s.enabled ? 'success' : 'neutral'} title={ADMIN_ONLY}>{s.enabled ? 'Enabled' : 'Disabled'}</Badge>
    )

  return (
    <div className="space-y-4">
      <PageHeader title="Data sources" description="Where estimates fetch their figures, and how each source is doing." className="mb-2" />
      {q.isPending ? (
        <SourcesSkeleton />
      ) : q.isError ? (
        <ErrorState title="Could not load sources." error={q.error} onRetry={() => void q.refetch()} />
      ) : !q.data.length ? (
        <EmptyState icon={<Database />} title="No sources configured" description="Sources appear here once the backend has them set up." />
      ) : (
        <>
          {!isAdmin && <p className="text-sm text-fg-muted">{ADMIN_ONLY}</p>}
          {downCount > 0 && (
            <Callout tone="danger" title="Some enabled sources are down">
              {downCount} enabled {downCount === 1 ? 'source is' : 'sources are'} reporting a failure. New estimates may be missing their figures.
            </Callout>
          )}
          {staleCount > 0 && (
            <Callout tone="warning" title="Health checks are out of date">
              {staleCount} enabled {staleCount === 1 ? 'source has' : 'sources have'} not been checked in over 2 days, so the status shown may no longer be true.
            </Callout>
          )}

          <form role="search" aria-label="Filter sources" onSubmit={(e) => e.preventDefault()} className="grid grid-cols-2 gap-3 rounded-lg border border-border bg-surface p-3 lg:grid-cols-5 lg:items-end">
            <Field label="Search" className="col-span-2">
              <div className="relative">
                <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-fg-subtle" />
                <Input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Name, publisher or licence" className="pl-9" />
              </div>
            </Field>
            <Field label="Tier">
              <Select value={tier} onChange={(e) => setTier(e.target.value)}>
                <option value="">All tiers</option>
                {['A', 'B', 'C', 'D'].map((t) => <option key={t} value={t}>Tier {t}</option>)}
              </Select>
            </Field>
            <Field label="Health">
              <Select value={health} onChange={(e) => setHealth(e.target.value)}>
                <option value="">All health</option>
                {Object.entries(HEALTH).map(([k, h]) => <option key={k} value={k}>{h.label} only</option>)}
              </Select>
            </Field>
            <Field label="Status">
              <Select value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="">All statuses</option>
                <option value="enabled">Enabled only</option>
                <option value="disabled">Disabled only</option>
              </Select>
            </Field>
            {!wide && (
              <Field label="Sort by" className="col-span-2">
                <Select
                  value={`${sort.key}:${sort.dir}`}
                  onChange={(e) => { const [key, dir] = e.target.value.split(':'); setSort({ key: key as SortKey, dir: dir as Sort['dir'] }) }}
                >
                  {(Object.keys(SORT_LABEL) as SortKey[]).map((k) => (
                    <option key={k} value={`${k}:asc`}>{k === 'health' ? 'Health: worst first' : `${SORT_LABEL[k]}: ${k === 'status' ? 'enabled first' : 'A to Z'}`}</option>
                  ))}
                </Select>
              </Field>
            )}
            {filtering && (
              <div className="col-span-2 lg:col-span-5">
                <Button variant="ghost" size="sm" onClick={clear}>Clear filters</Button>
              </div>
            )}
          </form>

          <p role="status" className="text-sm text-fg-muted">
            {filtering ? `Showing ${rows.length} of ${q.data.length} sources` : `${q.data.length} ${q.data.length === 1 ? 'source' : 'sources'}`}
          </p>

          {!rows.length ? (
            <EmptyState
              icon={<Search />}
              title="No sources match"
              description="Try a different search or clear the filters."
              action={<Button variant="secondary" onClick={clear}>Clear filters</Button>}
            />
          ) : wide ? (
            <Table caption="Data sources" captionHidden>
              <THead>
                <tr>
                  <SortHeader k="name" sort={sort} onSort={onSort} />
                  <SortHeader k="publisher" sort={sort} onSort={onSort} />
                  <SortHeader k="tier" sort={sort} onSort={onSort} />
                  <SortHeader k="health" sort={sort} onSort={onSort} />
                  <Th>Licence</Th>
                  <SortHeader k="status" sort={sort} onSort={onSort} />
                </tr>
              </THead>
              <TBody>
                {rows.map((s) => (
                  <Tr key={s.slug}>
                    <Td className="font-medium">{s.name}</Td>
                    <Td>{s.publisher}</Td>
                    <Td><TierBadge tier={s.default_tier} /></Td>
                    <Td>
                      <div className="space-y-1"><HealthPill s={s} /><Checked s={s} /></div>
                    </Td>
                    <Td><Licence s={s} /></Td>
                    <Td className="whitespace-nowrap">{control(s)}</Td>
                  </Tr>
                ))}
              </TBody>
            </Table>
          ) : (
            <ul className="space-y-3">
              {rows.map((s) => (
                <li key={s.slug} className="space-y-3 rounded-lg border border-border bg-surface p-4 shadow-xs">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-heading font-semibold text-fg-heading">{s.name}</p>
                      <p className="text-sm text-fg-muted">{s.publisher}</p>
                    </div>
                    <div className="shrink-0">{control(s)}</div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <TierBadge tier={s.default_tier} />
                    <HealthPill s={s} />
                  </div>
                  <Checked s={s} />
                  <Licence s={s} />
                </li>
              ))}
            </ul>
          )}

          <details className="rounded-lg border border-border bg-surface px-4 py-3 text-sm">
            <summary className="cursor-pointer font-medium text-fg-heading">What do the tiers mean?</summary>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-fg-muted marker:text-fg-subtle">
              {['A', 'B', 'C', 'D'].map((t) => <li key={t}>{tierExplanation(t)}</li>)}
            </ul>
            <p className="mt-2 text-fg-subtle">The default tier is the one a source's figures start with. It is shown beside every figure in an estimate.</p>
          </details>
        </>
      )}
      <ConfirmDialog
        open={!!confirm}
        onOpenChange={(o) => !o && setConfirm(null)}
        title={`Disable ${confirm?.name ?? 'source'}?`}
        description="New estimates will stop fetching from this source. Existing facts are kept."
        confirmLabel="Disable"
        cancelLabel="Keep enabled"
        tone="danger"
        onConfirm={() => { if (confirm) m.mutate(confirm); setConfirm(null) }}
      />
    </div>
  )
}
