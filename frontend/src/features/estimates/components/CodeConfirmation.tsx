import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Plus, RotateCcw, Search, Trash2 } from 'lucide-react'
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { toast } from 'sonner'
import { ApiError, errorMessage } from '../../../api/client'
import { confirmCodeMappings, getCodeMappings, type ConfirmMapping } from '../../../api/estimates'
import { searchCodes } from '../../../api/taxonomy'
import {
  Badge,
  Button,
  Callout,
  Card,
  cn,
  EmptyState,
  ErrorState,
  IconButton,
  Input,
  Popover,
  PopoverAnchor,
  PopoverContent,
  Select,
  Skeleton,
  Spinner,
  Switch,
  Table,
  TBody,
  Td,
  Th,
  THead,
  Tr,
} from '../../../components/ui'
import { formatPercent, toDecimal } from '../../../lib/decimal'
import { estimateKeys } from '../queryKeys'
import { CodeRole, type CodeRoleInfo } from './CodeRole'

type Row = ConfirmMapping & { title: string; confidence?: string } & CodeRoleInfo
const key = (r: { geography: string; system: string; code: string }) => `${r.geography}|${r.system}|${r.code}`

const SEARCH_ID = 'code-search'
const TITLE = 'Confirm industry codes'
const DESCRIPTION =
  'Check the codes proposed for each geography. Mark a code as niche when only part of the industry is in scope; a niche-share assumption is then added.'

export function CodeConfirmation({ estimateId, onConfirmed }: { estimateId: string; onConfirmed(): void }) {
  const qc = useQueryClient()
  const mappings = useQuery({
    queryKey: estimateKeys.codeMappings(estimateId),
    queryFn: () => getCodeMappings(estimateId),
  })
  const [rows, setRows] = useState<Row[] | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const hintId = useId()
  // The key of the row whose Remove button should take focus once the removed row is gone.
  const focusAfter = useRef<string | 'search' | null>(null)
  useEffect(() => {
    const target = focusAfter.current
    if (!target) return
    focusAfter.current = null
    const el =
      target === 'search'
        ? document.getElementById(SEARCH_ID)
        : document.querySelector<HTMLElement>(`[data-remove-key="${CSS.escape(target)}"]`)
    el?.focus()
  }, [rows])

  // Local edits start from the proposals; later refetches do not overwrite them.
  const proposed = useMemo<Row[]>(
    () =>
      (mappings.data?.results ?? []).map((m) => ({
        geography: m.geography,
        system: m.system,
        code: m.code,
        title: m.title,
        is_niche: m.is_niche,
        confidence: m.confidence,
        role: m.role,
        stage: m.stage,
        counted: m.counted,
        why: m.why,
      })),
    [mappings.data],
  )

  // Geography → classification system, learned from the proposals (e.g. US → naics_2022).
  const systems = useMemo(() => {
    const m = new Map<string, string>()
    for (const r of mappings.data?.results ?? []) if (!m.has(r.geography)) m.set(r.geography, r.system)
    return m
  }, [mappings.data])

  if (mappings.isPending) return <LoadingCard />
  if (mappings.isError)
    return <ErrorState title="Could not load proposed codes" error={mappings.error} onRetry={() => mappings.refetch()} />

  const list = rows ?? proposed
  const update = (k: string, patch: Partial<Row>) =>
    setRows(list.map((r) => (key(r) === k ? { ...r, ...patch } : r)))
  const remove = (k: string) => {
    const index = list.findIndex((r) => key(r) === k)
    const removed = list[index]
    if (!removed) return
    const rest = list.filter((r) => key(r) !== k)
    // Focus the row that moved into this place (the one before it when the last was removed), or the search box.
    const neighbour = rest[Math.min(index, rest.length - 1)]
    focusAfter.current = neighbour ? key(neighbour) : 'search'
    setRows(rest)
    // Undo puts the code back where it was; the toast outlives the row's remove button.
    toast(`Removed ${removed.code}`, {
      action: {
        label: 'Undo',
        onClick: () =>
          setRows((cur) => {
            const base = cur ?? proposed
            if (base.some((r) => key(r) === k)) return base
            const next = [...base]
            next.splice(Math.min(index, next.length), 0, removed)
            return next
          }),
      },
    })
  }
  const edited = rows !== null
  const add = (r: Row) => !list.some((x) => key(x) === key(r)) && setRows([...list, r])
  const selected = new Set(list.map(key))
  const nicheCount = list.filter((r) => r.is_niche).length

  const confirm = async () => {
    if (submitting) return
    setSubmitting(true)
    setError(null)
    try {
      await confirmCodeMappings(
        estimateId,
        list.map(({ geography, system, code, is_niche }) => ({ geography, system, code, is_niche })),
      )
      toast.success('Codes confirmed. Calculating…')
      await qc.invalidateQueries({ queryKey: estimateKeys.detail(estimateId) })
      onConfirmed()
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setError('This estimate is no longer waiting for confirmation. Refreshing…')
        void qc.invalidateQueries({ queryKey: estimateKeys.detail(estimateId) })
      } else if (e instanceof ApiError && e.status === 400) {
        setError(`Some codes were rejected: ${flatten(e.details) || e.message}`)
      } else setError(errorMessage(e))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Card title={TITLE} description={DESCRIPTION}>
      {/* A disabled fieldset stops every control inside while the codes are being confirmed. */}
      <fieldset disabled={submitting} className="m-0 min-w-0 space-y-4 border-0 p-0">
        {list.length === 0 ? (
          <EmptyState
            title="No codes selected"
            description="Search for codes below and add at least one, or go back to the codes we proposed."
            action={
              proposed.length > 0 ? (
                <Button variant="secondary" size="sm" onClick={() => setRows(null)}>
                  <RotateCcw aria-hidden />
                  Restore proposed codes
                </Button>
              ) : undefined
            }
          />
        ) : (
          <Table caption="Industry codes to confirm" captionHidden>
            <THead>
              <tr>
                <Th className="max-sm:hidden">Geography</Th>
                <Th>Code</Th>
                <Th>Title</Th>
                <Th className="max-sm:hidden">System</Th>
                <Th>Confidence</Th>
                <Th>Niche</Th>
                {/* relative: an absolutely positioned sr-only span would otherwise escape the table's scroller and widen the page. */}
                <Th className="relative">
                  <span className="sr-only">Remove</span>
                </Th>
              </tr>
            </THead>
            <TBody>
              {list.map((r) => (
                <Tr key={key(r)}>
                  <Td className="max-sm:hidden">{r.geography}</Td>
                  <Td className="font-mono text-xs whitespace-nowrap">
                    {r.code}
                    {/* On phones the Geography and System columns are dropped to save width; they move under the code. */}
                    <span className="block font-sans text-fg-muted sm:hidden">
                      {r.geography} · {r.system}
                    </span>
                  </Td>
                  <Td>
                    {r.title}
                    <CodeRole role={r.role} stage={r.stage} counted={r.counted} why={r.why} />
                  </Td>
                  <Td className="text-xs whitespace-nowrap text-fg-muted max-sm:hidden">{r.system}</Td>
                  <Td>{r.confidence ? <ConfidenceMeter value={r.confidence} /> : <Badge tone="info">Added</Badge>}</Td>
                  <Td>
                    <span className="inline-flex items-center gap-2 whitespace-nowrap">
                      <Switch
                        aria-label={`Niche: ${r.code} ${r.title}`}
                        checked={r.is_niche}
                        onCheckedChange={(checked) => update(key(r), { is_niche: checked })}
                      />
                      {/* Phones: the switch alone; the label stays available to screen readers. */}
                      <span aria-hidden className="text-xs text-fg-muted max-sm:sr-only">
                        {r.is_niche ? 'Part of industry' : 'Whole industry'}
                      </span>
                    </span>
                  </Td>
                  <Td className="text-right">
                    <IconButton
                      size="sm"
                      data-remove-key={key(r)}
                      label={`Remove ${r.code}`}
                      icon={<Trash2 />}
                      onClick={() => remove(key(r))}
                    />
                  </Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        )}

        <CodeSearch geographies={[...systems.keys()]} systems={systems} selected={selected} onAdd={add} />
      </fieldset>

      {/* Confirm bar: stays in view at the bottom of the viewport while the card scrolls. */}
      <div className="sticky bottom-0 z-(--z-sticky) -mx-4 mt-4 -mb-4 space-y-3 rounded-b-lg border-t border-border bg-surface px-4 py-3">
        {error && (
          <Callout tone="danger" role="alert">
            {error}
          </Callout>
        )}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p id={hintId} className="flex flex-wrap items-center gap-x-3 text-sm text-fg-muted">
            {list.length === 0
              ? 'Add at least one code to continue.'
              : `${list.length} ${list.length === 1 ? 'code' : 'codes'} selected${nicheCount ? `, ${nicheCount} niche` : ''}`}
            {edited && list.length > 0 && (
              <button
                type="button"
                onClick={() => setRows(null)}
                className="inline-flex items-center gap-1 rounded-sm text-link underline-offset-2 hover:underline"
              >
                <RotateCcw aria-hidden className="size-3.5" />
                Reset to proposed
              </button>
            )}
          </p>
          <Button onClick={confirm} loading={submitting} disabled={list.length === 0} aria-describedby={hintId}>
            Confirm codes and continue
          </Button>
        </div>
      </div>
    </Card>
  )
}

function LoadingCard() {
  return (
    <Card title={TITLE} description={DESCRIPTION}>
      <div role="status" className="space-y-3">
        <span className="sr-only">Loading proposed codes…</span>
        <Skeleton className="h-9" />
        <Skeleton className="h-8" />
        <Skeleton className="h-8" />
        <Skeleton className="h-10" />
      </div>
    </Card>
  )
}

// Fixed width classes so the bar needs no inline style (CSP). Index = round(confidence × 12).
const BAR_WIDTHS = [
  'w-0',
  'w-1/12',
  'w-2/12',
  'w-3/12',
  'w-4/12',
  'w-5/12',
  'w-6/12',
  'w-7/12',
  'w-8/12',
  'w-9/12',
  'w-10/12',
  'w-11/12',
  'w-full',
]

function confidenceLevel(v: number): 'High' | 'Medium' | 'Low' {
  if (v >= 0.75) return 'High'
  if (v >= 0.5) return 'Medium'
  return 'Low'
}

/** Bar plus text: the percentage and High/Medium/Low carry the meaning, the bar is decoration. */
function ConfidenceMeter({ value }: { value: string }) {
  const d = toDecimal(value)
  if (!d) return <span className="text-fg-muted">—</span>
  const v = Math.min(1, Math.max(0, d.toNumber()))
  const level = confidenceLevel(v)
  return (
    <div className="flex items-center gap-2 whitespace-nowrap">
      <span aria-hidden className="block h-1.5 w-16 shrink-0 overflow-hidden rounded-full bg-neutral-bg max-sm:hidden">
        <span
          className={cn(
            'block h-full rounded-full',
            BAR_WIDTHS[Math.round(v * 12)],
            level === 'High' ? 'bg-primary' : level === 'Medium' ? 'bg-secondary' : 'bg-border-strong',
          )}
        />
      </span>
      <span className="text-sm tabular-nums text-fg max-sm:sr-only">{formatPercent(value, 0)}</span>
      <span className="text-xs text-fg-muted max-sm:text-sm max-sm:text-fg">{level}</span>
    </div>
  )
}

function flatten(details: unknown): string {
  if (!details || typeof details !== 'object') return ''
  return Object.values(details as Record<string, unknown>)
    .flat(3)
    .filter((v) => typeof v === 'string')
    .join(' ')
}

function CodeSearch({
  geographies,
  systems,
  selected,
  onAdd,
}: {
  geographies: string[]
  systems: Map<string, string>
  selected: Set<string>
  onAdd(r: Row): void
}) {
  const [geo, setGeo] = useState(geographies[0] ?? '')
  const [geoText, setGeoText] = useState('')
  const [qInput, setQInput] = useState('')
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)
  const anchorRef = useRef<HTMLDivElement>(null)
  const listId = useId()
  useEffect(() => {
    const t = setTimeout(() => setQ(qInput.trim()), 300)
    return () => clearTimeout(t)
  }, [qInput])
  const geography = geographies.length ? geo : geoText.trim().toUpperCase()
  const system = systems.get(geography)

  const results = useQuery({
    queryKey: ['taxonomy', 'search', q, system],
    queryFn: ({ signal }) => searchCodes(q, system, 10, signal),
    enabled: q.length >= 2,
  })
  const options = results.data?.results ?? []

  const optionId = (i: number) => `${listId}-opt-${i}`
  const isAdded = (c: { system: string; code: string }) => selected.has(key({ geography, system: c.system, code: c.code }))
  const pick = (i: number) => {
    const c = options[i]
    if (!c || !geography || isAdded(c)) return
    onAdd({ geography, system: c.system, code: c.code, title: c.title, is_niche: false })
  }
  const showList = open && qInput.trim().length >= 2

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      if (!showList) setOpen(true)
      if (!options.length) return
      const step = e.key === 'ArrowDown' ? 1 : -1
      setActive((a) => (a < 0 && step < 0 ? options.length - 1 : (a + step + options.length) % options.length))
    } else if (e.key === 'Enter') {
      if (showList && active >= 0 && active < options.length) {
        e.preventDefault()
        pick(active)
      }
    } else if (e.key === 'Escape' && showList) {
      e.preventDefault()
      setOpen(false)
    }
  }

  return (
    <div className="space-y-2 border-t border-border pt-4">
      <h3 className="text-sm">Add another code</h3>
      <div className="flex flex-wrap items-center gap-2">
        {geographies.length ? (
          <Select aria-label="Geography" value={geo} onChange={(e) => setGeo(e.target.value)} className="w-28">
            {geographies.map((g) => (
              <option key={g}>{g}</option>
            ))}
          </Select>
        ) : (
          <Input aria-label="Geography" placeholder="US" value={geoText} onChange={(e) => setGeoText(e.target.value)} className="w-20" />
        )}
        <Popover open={showList} onOpenChange={setOpen}>
          <PopoverAnchor asChild>
            <div ref={anchorRef} className="relative min-w-0 flex-1">
              <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-fg-muted" />
              <Input
                id={SEARCH_ID}
                type="search"
                role="combobox"
                aria-label="Search industry codes"
                aria-autocomplete="list"
                aria-expanded={showList}
                aria-controls={showList ? listId : undefined}
                aria-activedescendant={showList && active >= 0 && active < options.length ? optionId(active) : undefined}
                autoComplete="off"
                placeholder="Search other codes, e.g. crop spraying"
                value={qInput}
                onChange={(e) => {
                  setQInput(e.target.value)
                  setActive(-1)
                  setOpen(e.target.value.trim().length >= 2)
                }}
                onFocus={() => qInput.trim().length >= 2 && setOpen(true)}
                onKeyDown={onKeyDown}
                className="pl-9"
              />
            </div>
          </PopoverAnchor>
          <PopoverContent
            className="w-(--radix-popover-trigger-width) p-1"
            // Focus stays in the input; the list is driven by aria-activedescendant.
            onOpenAutoFocus={(e) => e.preventDefault()}
            onCloseAutoFocus={(e) => e.preventDefault()}
            onInteractOutside={(e) => {
              if (anchorRef.current?.contains(e.target as Node)) e.preventDefault()
            }}
          >
            {results.isFetching && !results.data ? (
              <div className="p-2">
                <Spinner label="Searching…" />
              </div>
            ) : results.isError ? (
              <Callout tone="danger" role="alert">
                {errorMessage(results.error)}
              </Callout>
            ) : (
              <ul id={listId} role="listbox" aria-label="Search results" className="max-h-60 overflow-y-auto">
                {options.length === 0 && q.length >= 2 && !results.isFetching && (
                  <li role="presentation" className="px-2 py-2 text-fg-muted">
                    No matching codes.
                  </li>
                )}
                {options.map((c, i) => {
                  const added = isAdded(c)
                  const disabled = added || !geography
                  return (
                    <li
                      key={`${c.system}|${c.code}`}
                      id={optionId(i)}
                      role="option"
                      aria-selected={i === active}
                      aria-disabled={disabled || undefined}
                      onMouseEnter={() => setActive(i)}
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => pick(i)}
                      className={cn(
                        'flex items-center gap-2 rounded-sm px-2 py-1.5',
                        i === active && 'bg-surface-brand',
                        disabled ? 'cursor-not-allowed text-fg-subtle' : 'cursor-pointer',
                      )}
                    >
                      <span className="font-mono text-xs">{c.code}</span>
                      <span className="min-w-0 flex-1">{c.title}</span>
                      <span className="text-xs text-fg-muted">{c.system}</span>
                      {added ? (
                        <span className="inline-flex items-center gap-1 text-xs text-success-fg">
                          <Check aria-hidden className="size-3" />
                          Added
                        </span>
                      ) : (
                        <Plus aria-hidden className="size-4 text-fg-muted" />
                      )}
                    </li>
                  )
                })}
              </ul>
            )}
            {results.isFetching && results.data && (
              <div className="border-t border-border p-2">
                <Spinner label="Searching…" />
              </div>
            )}
          </PopoverContent>
        </Popover>
      </div>
      {!geography && <p className="text-xs text-fg-subtle">Enter a geography before adding a code.</p>}
      <p aria-live="polite" className="sr-only">
        {showList && results.data && !results.isFetching
          ? options.length === 0
            ? 'No matching codes.'
            : `${options.length} ${options.length === 1 ? 'code' : 'codes'} found. Use the arrow keys to choose one.`
          : ''}
      </p>
    </div>
  )
}
