import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import Decimal from 'decimal.js'
import { Plus, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { toast } from 'sonner'
import { getAssumptions, getEstimate, putSamSegments, putSomSettings, type SamSegment, type SamSegmentInput, type SomSettings } from '../../../api/results'
import type { Assumption, Estimate, Range } from '../../../api/types'
import { Badge, Button, Callout, Card, ConfirmDialog, ErrorState, Field, IconButton, Input, Select, Skeleton, Textarea, cn, useLatestWhileOpen } from '../../../components/ui'
import { estimateKey, useApplyRevision } from '../hooks/useEstimate'
import { assumptionsKey } from '../hooks/useUpdateAssumption'
import { trimZeros } from './valueFormat'

type Dimension = SamSegment['dimension']
const DIMENSIONS: { value: Dimension; label: string; example: string }[] = [
  { value: 'geography', label: 'Geography', example: 'e.g. DE, FR, US-CA' },
  { value: 'size_class', label: 'Size class', example: 'e.g. 10-49, 50-249' },
  { value: 'industry_code', label: 'Industry code', example: 'e.g. 62.01, 62.02' },
  { value: 'channel', label: 'Channel', example: 'e.g. direct, reseller' },
  { value: 'custom', label: 'Custom', example: 'e.g. enterprise, mid-market' },
]
const dimLabel = (d: string) => DIMENSIONS.find((x) => x.value === d)?.label ?? d.replace(/_/g, ' ')

const MAX_VALUES = 50
const MAX_VALUE_LENGTH = 100
const NUM = /^\d+(\.\d+)?$/
const EMPTY_RANGE: Range = { low: '', base: '', high: '' }
const isBlank = (r: Range) => !r.low && !r.base && !r.high
const sameRange = (a: Range, b: Range) => a.low === b.low && a.base === b.base && a.high === b.high
const pctOver100 = (r: Range) => [r.low, r.base, r.high].some((v) => NUM.test(v) && new Decimal(v).gt(100))
const rangeError = (r: Range) =>
  ![r.low, r.base, r.high].every((s) => NUM.test(s))
    ? 'Enter non-negative numbers'
    : new Decimal(r.low).gt(r.base) || new Decimal(r.base).gt(r.high)
      ? 'Low must not exceed base, and base must not exceed high'
      : null
const percentRangeError = (r: Range) => rangeError(r) ?? (pctOver100(r) ? 'Percentages must be between 0 and 100' : null)
const parseValues = (s: string) => s.split(',').map((v) => v.trim()).filter(Boolean)

/** `id` keeps a segment's inputs in place when another one is removed; it is never sent or compared. */
type Seg = { id: string; dimension: Dimension; values: string; share: Range; rationale: string }
/** What counts as an edit: everything but the id. */
const plain = (segs: Seg[]) => JSON.stringify(segs.map((s) => [s.dimension, s.values, s.share, s.rationale]))
let segCounter = 0
type SomForm = { horizon_years: string; share: Range; conversion_rate: Range; revenue_per_customer: Range }

const DEFAULT_SOM: SomForm = {
  horizon_years: '3',
  share: { low: '1', base: '3', high: '6' },
  conversion_rate: { low: '5', base: '10', high: '15' },
  revenue_per_customer: EMPTY_RANGE,
}

/** A saved assumption's range as form text ("25.000000" → "25"). */
const rangeOf = (a: Assumption | undefined): Range | undefined =>
  a ? { low: trimZeros(a.range.low), base: trimZeros(a.range.base), high: trimZeros(a.range.high) } : undefined

const firstFreeDimension = (segs: Seg[]) => DIMENSIONS.find((d) => !segs.some((s) => s.dimension === d.value))?.value ?? 'custom'
const newSeg = (taken: Seg[] = []): Seg => ({ id: `new-${++segCounter}`, dimension: firstFreeDimension(taken), values: '', share: EMPTY_RANGE, rationale: '' })
const EMPTY_SEG: Seg = { id: 'empty', dimension: 'geography', values: '', share: EMPTY_RANGE, rationale: '' }

type SegErrors = { dimension?: string; values?: string; share?: string; rationale?: string }

function validateSeg(s: Seg, all: Seg[]): SegErrors {
  const e: SegErrors = {}
  const values = parseValues(s.values)
  const hasShare = !isBlank(s.share)
  if (all.filter((x) => x.dimension === s.dimension).length > 1) e.dimension = 'Each dimension can be used once'
  if (!values.length && hasShare) e.values = 'Add at least one value, or remove this segment'
  else if (values.length > MAX_VALUES) e.values = `Use at most ${MAX_VALUES} values`
  else if (values.some((v) => v.length > MAX_VALUE_LENGTH)) e.values = `Each value can have at most ${MAX_VALUE_LENGTH} characters`
  if (hasShare) e.share = percentRangeError(s.share) ?? undefined
  const rationale = s.rationale.trim()
  if (rationale && rationale.length < 10) e.rationale = 'Rationale needs at least 10 characters'
  return e
}

const hasErrors = (e: SegErrors) => Object.values(e).some(Boolean)

/** Three labelled inputs (low, base, high) with a unit inside the field and one error for the group. */
function RangeFields({
  id,
  label,
  hint,
  suffix,
  value,
  error,
  onChange,
}: {
  id: string
  label: string
  hint?: string
  suffix?: string
  value: Range
  error?: string | null
  onChange: (r: Range) => void
}) {
  const hintId = hint ? `${id}-hint` : undefined
  const errId = error ? `${id}-error` : undefined
  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-medium text-fg">{label}</legend>
      <div className="grid grid-cols-3 gap-2 sm:gap-3">
        {(['low', 'base', 'high'] as const).map((k) => (
          <Field key={k} id={`${id}-${k}`} label={k[0].toUpperCase() + k.slice(1)}>
            <div className="relative">
              <Input
                inputMode="decimal"
                autoComplete="off"
                aria-invalid={error ? true : undefined}
                aria-describedby={[hintId, errId].filter(Boolean).join(' ') || undefined}
                className={cn(suffix && 'pr-12')}
                value={value[k]}
                onChange={(e) => onChange({ ...value, [k]: e.target.value.trim() })}
              />
              {suffix && (
                <span aria-hidden className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-sm text-fg-muted">
                  {suffix}
                </span>
              )}
            </div>
          </Field>
        ))}
      </div>
      {hint && (
        <p id={hintId} className="text-xs text-fg-subtle">
          {hint}
        </p>
      )}
      {/* No live-region role: after a failed save the focus moves to the first bad field, which reads this through aria-describedby. */}
      {error && (
        <p id={errId} className="text-xs font-medium text-danger-fg">
          {error}
        </p>
      )}
    </fieldset>
  )
}

const focusId = (id: string) => document.getElementById(id)?.focus()

export default function SamSomSettings({
  estimateId,
  currency,
  onDirtyChange,
}: {
  estimateId: string
  currency: string
  /** Reports whether either form holds unsaved edits, so the page can guard tab and route changes. */
  onDirtyChange?: (dirty: boolean) => void
}) {
  const qc = useQueryClient()
  const apply = useApplyRevision(estimateId)
  // The same queries the detail page and the assumptions list use, so no extra requests in the app.
  const estimateQ = useQuery({
    queryKey: estimateKey(estimateId),
    queryFn: ({ signal }) => getEstimate(estimateId, signal),
    staleTime: 60_000,
  })
  const assumptionsQ = useQuery({
    queryKey: assumptionsKey(estimateId),
    queryFn: async ({ signal }) => (await getAssumptions(estimateId, signal)) ?? [],
    staleTime: 60_000,
  })
  const spec = estimateQ.data?.spec
  const assumptions = assumptionsQ.data
  // Until both have loaded the form would show invented defaults as if they were saved values.
  const ready = !!estimateQ.data && !!assumptions
  const loadError = !ready && (estimateQ.isError || assumptionsQ.isError)

  // What the server has now: the estimate's SAM segments and SOM horizon, and the share assumptions behind them.
  const byKey = useMemo(() => new Map((Array.isArray(assumptions) ? assumptions : []).map((a) => [a.key, a])), [assumptions])
  const baselineShare = (dimension: string) => rangeOf(byKey.get(`sam_share_${dimension}`))
  const baselineSegs = useMemo<Seg[]>(
    () =>
      spec?.sam_segments?.length
        ? spec.sam_segments.map((s) => ({
            id: `saved-${s.dimension}`,
            dimension: s.dimension,
            values: s.values.join(', '),
            share: rangeOf(byKey.get(`sam_share_${s.dimension}`)) ?? EMPTY_RANGE,
            rationale: '',
          }))
        : [EMPTY_SEG],
    [spec, byKey],
  )
  const savedSom = useMemo(() => {
    const horizon = spec?.som?.horizon_years ?? estimateQ.data?.results?.find((r) => r.measure === 'SOM')?.horizon_years
    return {
      horizon_years: horizon != null ? String(horizon) : undefined,
      share: rangeOf(byKey.get('som_share')),
      conversion_rate: rangeOf(byKey.get('som_conversion_rate')),
      revenue_per_customer: rangeOf(byKey.get('som_revenue_per_customer')),
    }
  }, [spec, estimateQ.data, byKey])
  const baselineSom = useMemo<SomForm>(
    () => ({
      horizon_years: savedSom.horizon_years ?? DEFAULT_SOM.horizon_years,
      share: savedSom.share ?? DEFAULT_SOM.share,
      conversion_rate: savedSom.conversion_rate ?? DEFAULT_SOM.conversion_rate,
      revenue_per_customer: savedSom.revenue_per_customer ?? DEFAULT_SOM.revenue_per_customer,
    }),
    [savedSom],
  )
  const somIsNew = !!assumptions && !byKey.has('som_share') && !byKey.has('som_conversion_rate') && !byKey.has('som_revenue_per_customer')

  // The form shows the server's values until the person edits, then their edits win (also after saving).
  // `…Saved` is the state last saved from this form: it is what "unchanged" means until the server data catches up.
  const [segsLocal, setSegsLocal] = useState<Seg[] | null>(null)
  const [segsSaved, setSegsSaved] = useState<Seg[] | null>(null)
  const [somLocal, setSomLocal] = useState<SomForm | null>(null)
  const [somSaved, setSomSaved] = useState<SomForm | null>(null)
  const segs = segsLocal ?? baselineSegs
  const som = somLocal ?? baselineSom
  const [samTried, setSamTried] = useState(false)
  const [somTried, setSomTried] = useState(false)
  const [removing, setRemoving] = useState<number | null>(null)
  const focusNewSeg = useRef(false)
  // Where focus goes once a segment is gone: the removed button no longer exists.
  const afterRemove = useRef<{ id: string; viaDialog: boolean } | null>(null)

  const samDirty = segsLocal !== null && plain(segsLocal) !== plain(segsSaved ?? baselineSegs)
  const somDirty = somLocal !== null && JSON.stringify(somLocal) !== JSON.stringify(somSaved ?? baselineSom)
  const anyDirty = samDirty || somDirty
  useEffect(() => onDirtyChange?.(anyDirty), [anyDirty, onDirtyChange])
  useEffect(() => () => onDirtyChange?.(false), [onDirtyChange])

  const setSeg = (i: number, patch: Partial<Seg>) => setSegsLocal(segs.map((x, j) => (j === i ? { ...x, ...patch } : x)))
  useEffect(() => {
    if (focusNewSeg.current) {
      focusNewSeg.current = false
      focusId(`seg-val-${segs.length - 1}`)
    }
  }, [segs.length])
  // Removed without a dialog (an empty segment): move focus as soon as the list has re-rendered.
  useEffect(() => {
    const target = afterRemove.current
    if (target && !target.viaDialog) {
      afterRemove.current = null
      focusId(target.id)
    }
  }, [segs])

  const done = async (d: Parameters<typeof apply>[0], what: string) => {
    await apply(d)
    void qc.invalidateQueries({ queryKey: assumptionsKey(estimateId) })
    toast.success(`${what} saved. Results recalculated (revision ${d.revision}).`)
  }
  const sam = useMutation({
    mutationFn: (s: SamSegmentInput[]) => putSamSegments(estimateId, s),
    onSuccess: async (d, sent) => {
      await done(d, 'SAM segments')
      qc.setQueryData<Estimate>(estimateKey(estimateId), (old) =>
        old?.spec ? { ...old, spec: { ...old.spec, sam_segments: sent.map(({ dimension, values }) => ({ dimension, values })) } } : old,
      )
    },
  })
  const somM = useMutation({
    mutationFn: (s: SomSettings) => putSomSettings(estimateId, s),
    onSuccess: async (d, sent) => {
      await done(d, 'SOM settings')
      qc.setQueryData<Estimate>(estimateKey(estimateId), (old) =>
        old?.spec ? { ...old, spec: { ...old.spec, som: { ...old.spec.som, horizon_years: sent.horizon_years } } } : old,
      )
    },
  })

  const samErrors = segs.map((s) => (samTried ? validateSeg(s, segs) : {}))
  const saveSam = (e: FormEvent) => {
    e.preventDefault()
    setSamTried(true)
    const errs = segs.map((s) => validateSeg(s, segs))
    const bad = errs.findIndex(hasErrors)
    if (bad >= 0) {
      const err = errs[bad]
      focusId(err.dimension ? `seg-dim-${bad}` : err.values ? `seg-val-${bad}` : err.share ? `seg-share-${bad}-low` : `seg-why-${bad}`)
      return
    }
    const segments: SamSegmentInput[] = segs
      .filter((s) => parseValues(s.values).length)
      .map((s) => {
        // A share is only sent when it is new or changed, so an untouched share keeps its rationale and version.
        const base = baselineShare(s.dimension)
        const send = !isBlank(s.share) && !(base && sameRange(base, s.share))
        return {
          dimension: s.dimension,
          values: parseValues(s.values),
          ...(send ? { share: s.share, ...(s.rationale.trim() ? { rationale: s.rationale.trim() } : {}) } : {}),
        }
      })
    const snapshot = segs.map((s) => ({ ...s, rationale: '' }))
    sam.mutate(segments, {
      onSuccess: () => {
        setSegsLocal(snapshot)
        setSegsSaved(snapshot)
        setSamTried(false)
      },
    })
  }

  const years = Number(som.horizon_years)
  const somErrors = {
    horizon: som.horizon_years.trim() === '' || !Number.isInteger(years) || years < 1 || years > 10 ? 'Enter a whole number of years from 1 to 10' : undefined,
    share: percentRangeError(som.share),
    conversion: percentRangeError(som.conversion_rate),
    revenue: rangeError(som.revenue_per_customer),
  }
  const saveSom = (e: FormEvent) => {
    e.preventDefault()
    setSomTried(true)
    if (somErrors.horizon) return focusId('som-years')
    if (somErrors.share) return focusId('som-share-low')
    if (somErrors.conversion) return focusId('som-conv-low')
    if (somErrors.revenue) return focusId('som-rev-low')
    const snapshot = som
    somM.mutate(
      { ...som, horizon_years: years, revenue_per_customer: { ...som.revenue_per_customer, currency } },
      {
        onSuccess: () => {
          setSomLocal(snapshot)
          setSomSaved(snapshot)
          setSomTried(false)
        },
      },
    )
  }
  // Errors appear after the first Save press, not while typing.
  const shown = (e: string | null | undefined) => (somTried ? e : undefined)

  const removeAt = (i: number, viaDialog: boolean) => {
    const next = segs.filter((_, j) => j !== i)
    // Focus the Dimension of the segment that took its place (the previous one when the last was removed).
    afterRemove.current = { id: `seg-dim-${Math.max(0, Math.min(i, next.length - 1))}`, viaDialog }
    setSegsLocal(next.length ? next : [newSeg()])
  }
  const askRemove = (i: number) => {
    const s = segs[i]
    if (!s.values.trim() && isBlank(s.share) && !s.rationale.trim()) removeAt(i, false)
    else setRemoving(i)
  }
  const removingSeg = useLatestWhileOpen(removing !== null ? (segs[removing] ?? null) : null)
  const allDimensionsUsed = segs.length >= DIMENSIONS.length

  return (
    <section aria-labelledby="samsom-h" className="space-y-3">
      <div className="space-y-1">
        <h2 id="samsom-h" className="text-lg">
          SAM and SOM settings
        </h2>
        <p className="max-w-prose text-sm text-fg-muted">
          Narrow the market down to the part you can serve (SAM), then to the part you can win (SOM). Saving either form recalculates the results and creates a new revision.
        </p>
      </div>
      {!ready ? (
        loadError ? (
          <ErrorState
            title="Could not load the SAM and SOM settings"
            error={estimateQ.error ?? assumptionsQ.error}
            onRetry={() => {
              void estimateQ.refetch()
              void assumptionsQ.refetch()
            }}
          />
        ) : (
          <div role="status" className="grid gap-4 xl:grid-cols-2">
            <span className="sr-only">Loading SAM and SOM settings…</span>
            {[0, 1].map((i) => (
              <div key={i} aria-hidden className="space-y-3 rounded-lg border border-border bg-surface p-4">
                <Skeleton className="h-5 w-40" />
                <Skeleton className="h-10 w-full" />
                <Skeleton className="h-10 w-full" />
                <Skeleton className="h-8 w-24" />
              </div>
            ))}
          </div>
        )
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          <Card titleAs="h3" title="SAM segments" description="Who you can serve: filter the market by one or more dimensions.">
            <form onSubmit={saveSam} noValidate className="space-y-3">
              <p className="text-sm text-fg-muted">
                Each segment narrows the market by one dimension. A share is optional: leave it blank to keep the current share. A segment with no share is left out of the SAM calculation, and a rationale is recorded only when you change a share.
              </p>
              {segs.map((s, i) => {
                const err = samErrors[i] ?? {}
                const values = parseValues(s.values)
                const dim = DIMENSIONS.find((d) => d.value === s.dimension)
                return (
                  <fieldset key={s.id} className="space-y-3 rounded-md bg-surface-muted p-3">
                    <legend className="sr-only">Segment {i + 1}</legend>
                    <div className="flex items-end gap-2">
                      <Field id={`seg-dim-${i}`} label="Dimension" error={err.dimension} className="w-40 shrink-0">
                        <Select value={s.dimension} onChange={(e) => setSeg(i, { dimension: e.target.value as Dimension })}>
                          {DIMENSIONS.map((d) => (
                            <option key={d.value} value={d.value} disabled={d.value !== s.dimension && segs.some((x) => x.dimension === d.value)}>
                              {d.label}
                            </option>
                          ))}
                        </Select>
                      </Field>
                      <div className="grow" />
                      <IconButton label={`Remove segment ${i + 1}`} icon={<Trash2 />} onClick={() => askRemove(i)} />
                    </div>
                    <Field
                      id={`seg-val-${i}`}
                      label="Values"
                      hint={`Separate values with commas, ${dim?.example.replace('e.g. ', 'for example ') ?? ''}.`}
                      error={err.values}
                    >
                      <Input value={s.values} placeholder={dim?.example} onChange={(e) => setSeg(i, { values: e.target.value })} />
                    </Field>
                    {values.length > 0 && (
                      <ul aria-hidden className="-mt-1 flex flex-wrap gap-1">
                        {values.slice(0, MAX_VALUES).map((v, j) => (
                          <li key={j} className="max-w-full truncate rounded-sm bg-surface-brand px-1.5 py-0.5 text-xs text-fg">
                            {v}
                          </li>
                        ))}
                      </ul>
                    )}
                    <RangeFields
                      id={`seg-share-${i}`}
                      label="Share (%)"
                      suffix="%"
                      value={s.share}
                      error={err.share}
                      onChange={(share) => setSeg(i, { share })}
                    />
                    <Field id={`seg-why-${i}`} label="Rationale" error={err.rationale}>
                      <Textarea rows={2} value={s.rationale} onChange={(e) => setSeg(i, { rationale: e.target.value })} />
                    </Field>
                  </fieldset>
                )
              })}
              {sam.error && <SaveError error={sam.error} />}
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={allDimensionsUsed}
                  title={allDimensionsUsed ? 'Every dimension is already in use' : undefined}
                  onClick={() => {
                    focusNewSeg.current = true
                    setSegsLocal([...segs, newSeg(segs)])
                  }}
                >
                  <Plus aria-hidden />
                  Add segment
                </Button>
                <Button type="submit" size="sm" loading={sam.isPending} disabled={!samDirty}>
                  Save SAM
                </Button>
                {samDirty && !sam.isPending && <Badge tone="warning">Unsaved changes</Badge>}
              </div>
            </form>
          </Card>
          <Card titleAs="h3" title="SOM settings" description="What you can win: the share you reach, and what each customer is worth.">
            <form onSubmit={saveSom} className="space-y-4" noValidate>
              {somIsNew && (
                <Callout tone="info">This estimate has no saved SOM settings yet. The numbers below are starting points: adjust them, then save.</Callout>
              )}
              <Field
                id="som-years"
                label="Horizon (years)"
                hint="How far ahead the share is reached, 1 to 10 years."
                error={shown(somErrors.horizon)}
                className="w-40"
              >
                <Input
                  type="number"
                  min={1}
                  max={10}
                  step={1}
                  value={som.horizon_years}
                  onChange={(e) => setSomLocal({ ...som, horizon_years: e.target.value })}
                />
              </Field>
              <RangeFields
                id="som-share"
                label="Market share (%)"
                hint="Share of the SAM you can win within the horizon."
                suffix="%"
                value={som.share}
                error={shown(somErrors.share)}
                onChange={(share) => setSomLocal({ ...som, share })}
              />
              <RangeFields
                id="som-conv"
                label="Conversion rate (%)"
                hint="Share of reached prospects who become customers."
                suffix="%"
                value={som.conversion_rate}
                error={shown(somErrors.conversion)}
                onChange={(conversion_rate) => setSomLocal({ ...som, conversion_rate })}
              />
              <RangeFields
                id="som-rev"
                label={`Revenue per customer (${currency})`}
                hint="Revenue each customer brings in per year."
                suffix={currency}
                value={som.revenue_per_customer}
                error={shown(somErrors.revenue)}
                onChange={(revenue_per_customer) => setSomLocal({ ...som, revenue_per_customer })}
              />
              {somM.error && <SaveError error={somM.error} />}
              <div className="flex flex-wrap items-center gap-2">
                {/* Never-saved settings can be saved as they stand; otherwise Save waits for a change. */}
                <Button type="submit" size="sm" loading={somM.isPending} disabled={!somDirty && !somIsNew}>
                  Save SOM
                </Button>
                {somDirty && !somM.isPending && <Badge tone="warning">Unsaved changes</Badge>}
              </div>
            </form>
          </Card>
        </div>
      )}
      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(o) => !o && setRemoving(null)}
        title="Remove this segment?"
        description={
          removingSeg
            ? `The ${dimLabel(removingSeg.dimension).toLowerCase()} segment leaves the SAM once you press Save SAM. Nothing changes until then.`
            : ''
        }
        confirmLabel="Remove segment"
        tone="danger"
        onConfirm={() => {
          if (removing !== null) removeAt(removing, true)
          setRemoving(null)
        }}
        onCloseAutoFocus={(e) => {
          const target = afterRemove.current
          if (target?.viaDialog) {
            afterRemove.current = null
            e.preventDefault()
            focusId(target.id)
          }
        }}
      />
    </section>
  )
}

/** Inline, persistent feedback when a save fails (success is confirmed by a toast). */
function SaveError({ error }: { error: Error }) {
  return (
    <Callout tone="danger" role="alert" title="Could not save settings">
      {error.message || 'Please try again.'}
    </Callout>
  )
}
