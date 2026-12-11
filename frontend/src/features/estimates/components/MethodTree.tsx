import { useQueries, useQuery, type UseQueryResult } from '@tanstack/react-query'
import { ChevronRight, ChevronsDownUp, ChevronsUpDown } from 'lucide-react'
import { memo, useCallback, useId, useMemo, useState, type ReactNode } from 'react'
import { getFact } from '../../../api/facts'
import { getCalcNode, getEstimate, getMethodTree, getAssumptions } from '../../../api/results'
import type { CalcNode, Fact, MethodInput, MethodTree as MethodTreeData, Range } from '../../../api/types'
import { GradeBadge, TierBadge } from '../../../components/data'
import { Badge, Button, Callout, Card, Spinner, cn, type BadgeTone } from '../../../components/ui'
import { assumptionsKey } from '../hooks/useUpdateAssumption'
import { estimateKey } from '../hooks/useEstimate'
import { collectFactInputs } from './factInputs'
import { RangeStrip } from './RangeStrip'
import { formatUnitValue, formatWeight, humanize, prettyFormula, type UnitSpec } from './valueFormat'

type Ctx = { estimateId: string; onOpenFact: (id: string) => void; onOpenAssumption: (id: string) => void }
/** Ctx plus what the whole tree shares: expand/collapse-all state and how to read each assumption's and fact's unit. */
type Env = Ctx & { epoch: number; allOpen: boolean; units: Map<string, UnitSpec>; factUnits: Map<string, UnitSpec> }

/** Levels that start open: the result and its direct inputs. Deeper ones open on demand. */
const OPEN_LEVELS = 2

const MEASURE_NAMES: Record<string, string> = {
  TAM: 'Total addressable market',
  SAM: 'Serviceable addressable market',
  SOM: 'Serviceable obtainable market',
}

const STATUS: Record<string, { tone: BadgeTone; label: string }> = {
  ok: { tone: 'success', label: 'Calculated' },
  succeeded: { tone: 'success', label: 'Calculated' },
  insufficient_data: { tone: 'warning', label: 'Not enough data' },
  failed: { tone: 'danger', label: 'Failed' },
}

const EMPTY_DETAIL: Record<string, string> = {
  insufficient_data: 'There was not enough data to calculate this method, so it has no steps to show.',
  failed: 'This method failed, so there are no steps to show.',
}

const linkClass = 'rounded-sm text-left text-link underline underline-offset-2 hover:text-link-hover'
const nestedListClass = 'mt-1 ml-2 space-y-1.5 border-l border-border pl-4'

/** Large intermediate figures read as "158.6M"; the exact digits stay on hover. */
const compact = (v: string) => formatUnitValue(v, {}, 'compact')

function Formula({ children, raw }: { children: ReactNode; raw?: string }) {
  return (
    <code title={raw} className="rounded-sm bg-surface-muted px-1.5 py-0.5 font-mono text-xs text-fg">
      {children}
    </code>
  )
}

function RoleLabel({ role }: { role: string }) {
  return <span className="min-w-20 shrink-0 text-xs font-medium text-fg-subtle">{humanize(role)}</span>
}

function TruncatedNode({ input, env, depth }: { input: MethodInput; env: Env; depth: number }) {
  const [open, setOpen] = useState(false)
  const q = useQuery({
    queryKey: ['calc-node', env.estimateId, input.id],
    queryFn: ({ signal }) => getCalcNode(env.estimateId, input.id, signal),
    enabled: open,
  })
  if (!open)
    return (
      <button type="button" className={linkClass} onClick={() => setOpen(true)}>
        {input.label} (load more)
      </button>
    )
  if (q.isPending)
    return (
      <span className="inline-flex items-center gap-2 text-sm text-fg-muted">
        <Spinner label={`Loading ${input.label}…`} />
        <span aria-hidden>Loading {input.label}…</span>
      </span>
    )
  if (q.isError)
    return (
      <span role="alert" className="inline-flex flex-wrap items-center gap-2 text-sm text-danger-fg">
        Could not load {input.label}.
        <Button variant="link" size="sm" onClick={() => void q.refetch()}>
          Try again
        </Button>
      </span>
    )
  return <NodeView node={q.data} env={env} depth={depth} />
}

const InputView = memo(function InputView({ input, env, depth }: { input: MethodInput; env: Env; depth: number }) {
  if (input.kind === 'fact')
    return (
      <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <RoleLabel role={input.role} />
        <button type="button" className={linkClass} onClick={() => env.onOpenFact(input.id)}>
          {input.label}
        </button>
        {input.value && (
          <span data-numeric className="font-medium text-fg" title="Value as sourced">
            {formatUnitValue(input.value, env.factUnits.get(input.id))}
          </span>
        )}
        {input.tier && <TierBadge tier={input.tier} />}
      </span>
    )
  if (input.kind === 'assumption') {
    const spec = env.units.get(input.id) ?? {}
    return (
      <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <RoleLabel role={input.role} />
        <button type="button" className={linkClass} onClick={() => env.onOpenAssumption(input.id)}>
          {input.label}
        </button>
        <Badge tone="info">Assumption</Badge>
        <RangeStrip range={input.range} format={(v) => formatUnitValue(v, spec)} />
      </span>
    )
  }
  if (input.node && !input.node.truncated) return <NodeView node={input.node} env={env} depth={depth} />
  return (
    <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
      <RoleLabel role={input.role} />
      <TruncatedNode input={input} env={env} depth={depth} />
    </span>
  )
})

/** A calculation node: a disclosure button (aria-expanded) over a nested list of its inputs. */
const NodeView = memo(function NodeView({ node, env, depth, showRange = true }: { node: CalcNode; env: Env; depth: number; showRange?: boolean }) {
  const [open, setOpen] = useState(depth < OPEN_LEVELS)
  // "Expand all" / "Collapse all" bump the epoch; adopt the new state once per bump (during render, no effect needed).
  const [seenEpoch, setSeenEpoch] = useState(env.epoch)
  if (seenEpoch !== env.epoch) {
    setSeenEpoch(env.epoch)
    setOpen(env.allOpen)
  }
  const listId = useId()
  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 py-0.5 text-sm">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={listId}
          onClick={() => setOpen(!open)}
          className="inline-flex items-center gap-1 rounded-sm font-medium text-fg hover:text-link"
        >
          <ChevronRight aria-hidden className={cn('size-4 shrink-0 text-fg-muted transition-transform', open && 'rotate-90')} />
          {node.label}
        </button>
        {node.expression && <Formula raw={node.expression}>{prettyFormula(node.expression)}</Formula>}
        {showRange && <RangeStrip range={node.range} format={compact} />}
      </div>
      <ul id={listId} hidden={!open} className={nestedListClass}>
        {open &&
          node.inputs.map((i) => (
            <li key={`${i.kind}-${i.id}-${i.role}`}>
              <InputView input={i} env={env} depth={depth + 1} />
            </li>
          ))}
      </ul>
    </div>
  )
})

const sameRange = (a: Range, b: Range) => a.low === b.low && a.base === b.base && a.high === b.high

/** Units of every assumption by id, so ranges in the tree read "35%" or "USD 660", not "35". Optional: no units if it fails. */
function useAssumptionUnits(estimateId: string) {
  const q = useQuery({
    queryKey: assumptionsKey(estimateId),
    queryFn: async ({ signal }) => (await getAssumptions(estimateId, signal)) ?? [],
    staleTime: 60_000,
  })
  return useMemo(() => {
    const m = new Map<string, UnitSpec>()
    if (Array.isArray(q.data)) for (const a of q.data) m.set(a.id, { unit: a.unit, currency: (a as { currency?: string | null }).currency })
    return m
  }, [q.data])
}

/**
 * Unit and currency of each fact the tree uses, so "2400000" reads "2,400,000 enterprises" or "USD 600".
 * The same per-fact query the source ledger and the fact drawer use (cached for five minutes);
 * values show without a unit until it arrives.
 */
function useFactUnits(tree: MethodTreeData | undefined) {
  const ids = useMemo(() => (tree ? collectFactInputs(tree).map((f) => f.id) : []), [tree])
  const combine = useCallback(
    (results: UseQueryResult<Fact>[]) => {
      const m = new Map<string, UnitSpec>()
      results.forEach((r, i) => {
        if (r.data && typeof r.data === 'object') m.set(ids[i], { unit: r.data.unit, currency: r.data.currency })
      })
      return m
    },
    [ids],
  )
  return useQueries({
    queries: ids.map((id) => ({
      queryKey: ['fact', id],
      queryFn: ({ signal }: { signal: AbortSignal }) => getFact(id, signal),
      staleTime: 5 * 60_000,
    })),
    combine,
  })
}

/** Currency per measure, read from the estimate the detail page already loaded (no extra request). */
function useMeasureCurrencies(estimateId: string) {
  const q = useQuery({
    queryKey: estimateKey(estimateId),
    queryFn: ({ signal }) => getEstimate(estimateId, signal),
    enabled: false,
  })
  return (measure: string) => q.data?.results?.find((r) => r.measure === measure)?.currency ?? q.data?.results?.[0]?.currency
}

const hasDetail = (tree: MethodTreeData) => tree.measures.some((m) => m.methods.some((me) => me.root))

export default function MethodTree({ revision, ...ctx }: Ctx & { revision?: number }) {
  const q = useQuery({
    queryKey: ['method-tree', ctx.estimateId, revision],
    queryFn: ({ signal }) => getMethodTree(ctx.estimateId, revision, signal),
  })
  const units = useAssumptionUnits(ctx.estimateId)
  const factUnits = useFactUnits(q.data)
  const currencyOf = useMeasureCurrencies(ctx.estimateId)
  const [view, setView] = useState({ epoch: 0, allOpen: true })
  const { estimateId, onOpenFact, onOpenAssumption } = ctx
  // One stable object, so the memoised tree nodes only re-render when something they show has changed.
  const env = useMemo<Env>(
    () => ({ estimateId, onOpenFact, onOpenAssumption, units, factUnits, ...view }),
    [estimateId, onOpenFact, onOpenAssumption, units, factUnits, view],
  )
  const setAll = (allOpen: boolean) => setView((v) => ({ epoch: v.epoch + 1, allOpen }))
  return (
    <section aria-labelledby="mt-h" className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <h2 id="mt-h" className="text-lg">
            How it was calculated
          </h2>
          <p className="max-w-prose text-sm text-fg-muted">
            Each result is built from sourced facts and assumptions. Select a figure to see where it came from.
          </p>
        </div>
        {q.data && hasDetail(q.data) && (
          <div className="flex gap-1">
            <Button variant="ghost" size="sm" onClick={() => setAll(true)}>
              <ChevronsUpDown aria-hidden />
              Expand all
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setAll(false)}>
              <ChevronsDownUp aria-hidden />
              Collapse all
            </Button>
          </div>
        )}
      </div>
      {q.isPending ? (
        <p className="flex items-center gap-2 text-sm text-fg-muted">
          <Spinner label="Loading method tree…" />
          <span aria-hidden>Loading method tree…</span>
        </p>
      ) : q.isError ? (
        <Callout
          tone="danger"
          role="alert"
          action={
            <Button variant="secondary" size="sm" onClick={() => q.refetch()}>
              Try again
            </Button>
          }
        >
          Could not load the method tree.
        </Callout>
      ) : !q.data.measures.length ? (
        <p className="text-sm text-fg-muted">No calculation methods yet.</p>
      ) : (
        q.data.measures.map((m) => {
          const cardSpec: UnitSpec = { unit: 'money', currency: currencyOf(m.measure) }
          const money = (v: string) => formatUnitValue(v, cardSpec, 'compact')
          return (
            <section key={m.measure} aria-labelledby={`mt-${m.measure}`} className="space-y-3">
              <div className="flex flex-wrap items-baseline gap-x-3">
                <h3 id={`mt-${m.measure}`} className="text-base">
                  {m.measure}
                </h3>
                {MEASURE_NAMES[m.measure] && <span className="text-sm text-fg-muted">{MEASURE_NAMES[m.measure]}</span>}
              </div>
              <ul className="space-y-3">
                {m.methods.map((me) => {
                  const status = STATUS[me.status] ?? { tone: 'neutral' as const, label: humanize(me.status) }
                  return (
                    <li key={me.method}>
                      <Card
                        titleAs="h4"
                        title={humanize(me.method)}
                        description={
                          <span title={me.formula_id}>
                            <span className="sr-only">Formula: </span>
                            {prettyFormula(me.formula_id)}
                          </span>
                        }
                      >
                        <div className="mb-3 flex flex-wrap items-center gap-2">
                          {me.grade && <GradeBadge grade={me.grade} />}
                          <Badge tone={status.tone}>{status.label}</Badge>
                          {me.weight && (
                            <span className="text-xs text-fg-muted" title="How much this method counts towards the blended result">
                              Weight {formatWeight(me.weight)}
                            </span>
                          )}
                        </div>
                        {me.range && <RangeStrip range={me.range} format={money} variant="tiles" className="mb-3 max-w-md" />}
                        {me.root ? (
                          <NodeView node={me.root} env={env} depth={0} showRange={!me.range || !sameRange(me.range, me.root.range)} />
                        ) : (
                          <p className="text-sm text-fg-muted">
                            No calculation detail for this method.
                            {EMPTY_DETAIL[me.status] && ` ${EMPTY_DETAIL[me.status]}`}
                          </p>
                        )}
                      </Card>
                    </li>
                  )
                })}
              </ul>
            </section>
          )
        })
      )}
    </section>
  )
}
