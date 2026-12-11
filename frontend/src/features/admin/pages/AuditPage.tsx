import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ArrowRight, ChevronDown, ChevronLeft, ChevronRight, ScrollText, X } from 'lucide-react'
import { Fragment, useId, useMemo, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import { KNOWN_AUDIT_ACTIONS, KNOWN_AUDIT_OBJECT_TYPES, listAuditEvents, type AuditEvent } from '../../../api/audit'
import { ApiError } from '../../../api/client'
import { usePermissions } from '../../../auth/usePermissions'
import { PageHeader } from '../../../components/layout/PageHeader'
import { Button, Callout, cn, EmptyState, ErrorState, Field, Input, Skeleton, Table, TBody, Td, Th, THead, Tr } from '../../../components/ui'
import { formatDate } from '../../../lib/format'
import { summariseData, hasData } from '../auditDiff'
import { CopyButton } from '../CopyButton'
import { timeAgo, useIsWide } from '../lib'

const FILTERS = [
  { k: 'object_type', label: 'Object type', list: KNOWN_AUDIT_OBJECT_TYPES, hint: 'e.g. estimate' },
  { k: 'object_id', label: 'Object ID', list: undefined, hint: 'Exact ID' },
  { k: 'action', label: 'Action', list: KNOWN_AUDIT_ACTIONS, hint: 'e.g. source.disabled' },
] as const
type FilterKey = (typeof FILTERS)[number]['k']
type Draft = Record<FilterKey, string>

const EMPTY: Draft = { object_type: '', object_id: '', action: '' }
const COLS = 5

/** Monospace id with a copy button. IDs are long UUIDs, so show the start and keep the full value in the title. */
function Mono({ value, what, short }: { value: string; what: string; short?: boolean }) {
  const text = short && value.length > 12 ? `${value.slice(0, 8)}…` : value
  return (
    <span className="inline-flex items-center gap-1 align-middle">
      <code title={value} className="font-mono text-xs break-all text-fg-muted">{text}</code>
      <CopyButton value={value} what={what} />
    </span>
  )
}

function Actor({ ev }: { ev: AuditEvent }) {
  const id = ev.actor?.id ?? ev.actor_id
  if (!id) return <span className="text-fg-muted">System</span>
  return ev.actor?.display_name ? (
    <span title={id}>{ev.actor.display_name}</span>
  ) : (
    <Mono value={id} what="actor ID" short />
  )
}

function ObjectRef({ ev }: { ev: AuditEvent }) {
  return (
    <div className="flex flex-wrap items-center gap-x-2">
      <p className="font-medium">{ev.object_type}</p>
      {ev.object_type === 'estimate' && ev.object_id !== '-' ? (
        <div className="inline-flex items-center gap-1">
          <Link to={`/estimates/${encodeURIComponent(ev.object_id)}`} className="font-mono text-xs break-all">{ev.object_id}</Link>
          <CopyButton value={ev.object_id} what="object ID" />
        </div>
      ) : ev.object_id && ev.object_id !== '-' ? (
        <Mono value={ev.object_id} what="object ID" />
      ) : null}
    </div>
  )
}

function When({ iso }: { iso: string }) {
  return (
    <time dateTime={iso} title={timeAgo(iso)} className="block whitespace-nowrap">
      {formatDate(iso)}
      <span className="block text-xs text-fg-subtle">{timeAgo(iso)}</span>
    </time>
  )
}

/** The disclosure button. Its name stays "Show changes" / "Hide changes" for every event. */
function ChangesToggle({ ev, open, onToggle, panelId }: { ev: AuditEvent; open: boolean; onToggle: () => void; panelId: string }) {
  if (!hasData(ev.data)) return <span className="text-fg-subtle">No changes recorded</span>
  return (
    <Button variant="ghost" size="sm" aria-expanded={open} aria-controls={panelId} onClick={onToggle} className="-ml-2">
      <ChevronDown aria-hidden className={cn('transition-transform duration-(--motion-fast)', open && 'rotate-180')} />
      {open ? 'Hide changes' : 'Show changes'}
    </Button>
  )
}

/** Old to new values, highlighted, with context fields underneath. Not colour alone: strike-through and an arrow too. */
function ChangeList({ data, id }: { data: AuditEvent['data']; id: string }) {
  const { changes, context, unchanged } = useMemo(() => summariseData(data), [data])
  return (
    <div id={id} className="space-y-3 rounded-md bg-surface-muted p-3 text-sm">
      {changes.length > 0 && (
        <dl className="space-y-1.5">
          {changes.map((c) => (
            <div key={c.key} className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <dt className="min-w-24 font-mono text-xs font-semibold text-fg">{c.key}</dt>
              <dd className="flex flex-wrap items-center gap-1.5">
                {c.before === null ? (
                  <span className="text-xs text-fg-subtle italic">not set</span>
                ) : (
                  <span className="rounded-sm bg-danger-bg px-1.5 py-0.5 break-all text-danger-fg line-through">
                    <span className="sr-only">was </span>
                    {c.before}
                  </span>
                )}
                <ArrowRight aria-hidden className="size-3.5 shrink-0 text-fg-subtle" />
                {c.after === null ? (
                  <span className="text-xs text-fg-subtle italic">removed</span>
                ) : (
                  <span className="rounded-sm bg-success-bg px-1.5 py-0.5 font-medium break-all text-success-fg">
                    <span className="sr-only">now </span>
                    {c.after}
                  </span>
                )}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {unchanged > 0 && (
        <p className="text-xs text-fg-subtle">{unchanged} unchanged {unchanged === 1 ? 'field' : 'fields'} not shown.</p>
      )}
      {context.length > 0 && (
        <dl className={cn('space-y-1', changes.length > 0 && 'border-t border-border pt-2')}>
          {context.map((c) => (
            <div key={c.key} className="flex flex-wrap items-baseline gap-x-3">
              <dt className="min-w-24 font-mono text-xs text-fg-muted">{c.key}</dt>
              <dd className="font-mono text-xs break-all text-fg">{c.value}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  )
}

function AuditSkeleton({ rows = 8 }: { rows?: number }) {
  return (
    <div role="status" className="overflow-hidden rounded-md border border-border bg-surface">
      <span className="sr-only">Loading audit events…</span>
      <div className="h-10 bg-table-header" />
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-6 border-b border-border px-3 py-3 last:border-b-0">
          <Skeleton className="h-8 w-28" />
          <Skeleton className="h-4 w-24" />
          <Skeleton className="hidden h-4 w-36 sm:block" />
          <Skeleton className="hidden h-8 w-24 md:block" />
          <Skeleton className="ml-auto h-6 w-28" />
        </div>
      ))}
    </div>
  )
}

export default function AuditPage() {
  const { isAdmin } = usePermissions()
  const wide = useIsWide()
  const [params, setParams] = useSearchParams()
  const applied: Draft = { object_type: params.get('object_type') ?? '', object_id: params.get('object_id') ?? '', action: params.get('action') ?? '' }
  const appliedKey = JSON.stringify(applied)

  // The form edits a draft; Apply (or Enter) writes it to the URL, which drives the query.
  const [draft, setDraft] = useState<Draft>(applied)
  const [seenKey, setSeenKey] = useState(appliedKey)
  if (seenKey !== appliedKey) { setSeenKey(appliedKey); setDraft(applied) } // browser back/forward, shared link

  const [cursors, setCursors] = useState<string[]>([]) // stack of cursors for back navigation
  const [cursorKey, setCursorKey] = useState(appliedKey)
  if (cursorKey !== appliedKey) { setCursorKey(appliedKey); setCursors([]) } // new filters start at page 1
  const cursor = cursors.at(-1)

  const [open, setOpen] = useState<Set<string>>(new Set())
  const uid = useId()

  const q = useQuery({
    queryKey: ['audit', applied, cursor],
    queryFn: ({ signal }) => listAuditEvents({ ...applied, cursor }, signal),
    enabled: isAdmin,
    placeholderData: keepPreviousData,
    retry: (n, e) => !(e instanceof ApiError && e.status === 403) && n < 2,
  })
  const suggestions = useMemo(() => {
    const seen = q.data?.results ?? []
    return {
      object_type: [...new Set<string>([...KNOWN_AUDIT_OBJECT_TYPES, ...seen.map((e) => e.object_type)])].sort(),
      action: [...new Set<string>([...KNOWN_AUDIT_ACTIONS, ...seen.map((e) => e.action)])].sort(),
    }
  }, [q.data])

  if (!isAdmin || (q.error instanceof ApiError && q.error.status === 403))
    return (
      <div>
        <PageHeader title="Audit log" />
        <Callout tone="warning" role="alert">Only administrators can read the audit log.</Callout>
      </div>
    )

  const write = (next: Draft) => {
    const p = new URLSearchParams()
    for (const { k } of FILTERS) if (next[k].trim()) p.set(k, next[k].trim())
    setParams(p)
  }
  const apply = (e: FormEvent) => { e.preventDefault(); write(draft) }
  const remove = (k: FilterKey) => write({ ...applied, [k]: '' })
  const clear = () => write(EMPTY)
  const toggle = (id: string) => setOpen((s) => { const n = new Set(s); if (!n.delete(id)) n.add(id); return n })

  const chips = FILTERS.filter(({ k }) => applied[k])
  const dirty = FILTERS.some(({ k }) => draft[k].trim() !== applied[k])
  const results = q.data?.results ?? []
  const stale = q.isPlaceholderData // showing the previous page while the next loads
  const panelId = (ev: AuditEvent) => `${uid}-changes-${ev.id}`

  return (
    <div className="space-y-4">
      <PageHeader title="Audit log" description="Who changed what, and when." className="mb-2" />
      <form
        onSubmit={apply}
        aria-label="Filter audit events"
        className="grid items-end gap-3 rounded-lg border border-border bg-surface p-4 sm:grid-cols-2 lg:grid-cols-4"
      >
        {FILTERS.map(({ k, label, hint }) => (
          <Field key={k} label={label} id={`audit-${k}`}>
            <Input
              value={draft[k]}
              onChange={(e) => setDraft({ ...draft, [k]: e.target.value })}
              placeholder={hint}
              list={k === 'object_id' ? undefined : `${uid}-${k}`}
              autoComplete="off"
              spellCheck={false}
            />
          </Field>
        ))}
        {(['object_type', 'action'] as const).map((k) => (
          <datalist key={k} id={`${uid}-${k}`}>
            {suggestions[k].map((v) => <option key={v} value={v} />)}
          </datalist>
        ))}
        <div className="flex gap-2 sm:col-span-2 lg:col-span-1">
          <Button type="submit">Apply</Button>
          {(chips.length > 0 || dirty) && <Button variant="ghost" onClick={() => { setDraft(EMPTY); clear() }}>Clear filters</Button>}
        </div>
      </form>

      {chips.length > 0 && (
        <ul aria-label="Active filters" className="flex flex-wrap gap-2">
          {chips.map(({ k, label }) => (
            <li key={k} className="inline-flex items-center gap-1 rounded-full bg-info-bg py-0.5 pr-1 pl-3 text-sm text-info-fg">
              <span>
                {label}: <span className="font-mono text-xs font-semibold">{applied[k]}</span>
              </span>
              <button
                type="button"
                onClick={() => remove(k)}
                aria-label={`Remove filter ${label}: ${applied[k]}`}
                className="inline-flex size-6 items-center justify-center rounded-full hover:bg-info-border"
              >
                <X aria-hidden className="size-3.5" />
              </button>
            </li>
          ))}
        </ul>
      )}

      {q.isPending ? (
        <AuditSkeleton />
      ) : q.isError ? (
        <ErrorState title="Could not load audit events." error={q.error} onRetry={() => void q.refetch()} />
      ) : !results.length ? (
        <EmptyState
          icon={<ScrollText />}
          title="No events match."
          description={chips.length ? 'Try different filters, or clear them to see every event.' : 'Nothing has been recorded yet.'}
          action={chips.length ? <Button variant="secondary" onClick={() => { setDraft(EMPTY); clear() }}>Clear filters</Button> : undefined}
        />
      ) : (
        <div aria-busy={stale || undefined} className={cn('transition-opacity duration-(--motion-fast)', stale && 'opacity-60')}>
          {wide ? (
            <Table caption="Audit events" captionHidden>
              <THead>
                <tr>
                  <Th>When</Th>
                  <Th>Actor</Th>
                  <Th>Action</Th>
                  <Th>Object</Th>
                  <Th>Changes</Th>
                </tr>
              </THead>
              <TBody>
                {results.map((ev) => {
                  const id = String(ev.id)
                  const isOpen = open.has(id) && hasData(ev.data)
                  return (
                    <Fragment key={id}>
                      <Tr className={cn(isOpen && 'border-b-0')}>
                        <Td><When iso={ev.occurred_at} /></Td>
                        <Td><Actor ev={ev} /></Td>
                        <Td><code className="font-mono text-xs">{ev.action}</code></Td>
                        <Td><ObjectRef ev={ev} /></Td>
                        <Td><ChangesToggle ev={ev} open={isOpen} onToggle={() => toggle(id)} panelId={panelId(ev)} /></Td>
                      </Tr>
                      {isOpen && (
                        <Tr>
                          <Td colSpan={COLS} className="pt-0 pb-3"><ChangeList data={ev.data} id={panelId(ev)} /></Td>
                        </Tr>
                      )}
                    </Fragment>
                  )
                })}
              </TBody>
            </Table>
          ) : (
            <ul className="space-y-3">
              {results.map((ev) => {
                const id = String(ev.id)
                const isOpen = open.has(id) && hasData(ev.data)
                return (
                  <li key={id} className="space-y-2 rounded-lg border border-border bg-surface p-4 shadow-xs">
                    <div className="flex items-start justify-between gap-3">
                      <code className="font-mono text-sm font-semibold break-all text-fg-heading">{ev.action}</code>
                      <div className="shrink-0 text-right text-sm"><When iso={ev.occurred_at} /></div>
                    </div>
                    <dl className="space-y-1 text-sm">
                      <div className="flex items-baseline gap-3">
                        <dt className="w-14 shrink-0 text-fg-muted">Actor</dt>
                        <dd className="min-w-0"><Actor ev={ev} /></dd>
                      </div>
                      <div className="flex items-baseline gap-3">
                        <dt className="w-14 shrink-0 text-fg-muted">Object</dt>
                        <dd className="min-w-0"><ObjectRef ev={ev} /></dd>
                      </div>
                    </dl>
                    <ChangesToggle ev={ev} open={isOpen} onToggle={() => toggle(id)} panelId={panelId(ev)} />
                    {isOpen && <ChangeList data={ev.data} id={panelId(ev)} />}
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      )}

      <nav aria-label="Pagination" className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Button variant="secondary" size="sm" disabled={!cursors.length || stale} onClick={() => setCursors(cursors.slice(0, -1))}>
          <ChevronLeft aria-hidden />
          Previous
        </Button>
        <Button
          variant="secondary"
          size="sm"
          disabled={!q.data?.next_cursor || stale}
          onClick={() => q.data?.next_cursor && setCursors([...cursors, q.data.next_cursor])}
        >
          Next
          <ChevronRight aria-hidden />
        </Button>
        {q.data && results.length > 0 && (
          <p role="status" className="w-full text-sm text-fg-muted sm:w-auto">
            Page {cursors.length + 1} · {results.length} {results.length === 1 ? 'event' : 'events'}
            {q.data.next_cursor ? '' : ' · end of log'}
          </p>
        )}
      </nav>
    </div>
  )
}
