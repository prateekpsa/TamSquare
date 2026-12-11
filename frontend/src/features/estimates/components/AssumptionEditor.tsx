import { zodResolver } from '@hookform/resolvers/zod'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import Decimal from 'decimal.js'
import { Pencil } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type ComponentProps } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'
import { getAssumptions } from '../../../api/results'
import type { Assumption } from '../../../api/types'
import { Badge, Button, Callout, Card, ConfirmDialog, Dialog, EmptyState, Field, Input, Skeleton, Textarea, cn } from '../../../components/ui'
import { assumptionsKey, useUpdateAssumption } from '../hooks/useUpdateAssumption'
import { estimateKey } from '../hooks/useEstimate'
import { RangeStrip } from './RangeStrip'
import { formatUnitValue, trimZeros, unitHint, unitSuffix, type UnitSpec } from './valueFormat'

/** The API also sends the currency of a money assumption. */
type AssumptionRow = Assumption & { currency?: string | null }

const NUM = /^-?\d+(\.\d+)?$/
const num = z.string().trim().regex(NUM, 'Enter a number')
const RATIONALE_MAX = 2000

function makeSchema(unit: string) {
  return z
    .object({
      low: num,
      base: num,
      high: num,
      rationale: z.string().trim().min(10, 'At least 10 characters').max(RATIONALE_MAX, `At most ${RATIONALE_MAX} characters`),
    })
    .superRefine((v, ctx) => {
      if (![v.low, v.base, v.high].every((s) => NUM.test(s.trim()))) return
      const [lo, ba, hi] = [v.low, v.base, v.high].map((s) => new Decimal(s.trim()))
      if (lo.gt(ba)) ctx.addIssue({ code: 'custom', path: ['base'], message: 'Base must be at least the low value' })
      if (ba.gt(hi)) ctx.addIssue({ code: 'custom', path: ['high'], message: 'High must be at least the base value' })
      if (unit === 'percent')
        (['low', 'base', 'high'] as const).forEach((k, i) => {
          const d = [lo, ba, hi][i]
          if (d.lt(0) || d.gt(100)) ctx.addIssue({ code: 'custom', path: [k], message: 'Must be between 0 and 100' })
        })
    })
}
type FormValues = z.infer<ReturnType<typeof makeSchema>>

const errStatus = (e: unknown) => (e as { status?: number } | null)?.status
const isConflict = (e: unknown) => errStatus(e) === 412 || errStatus(e) === 409

const specOf = (a: AssumptionRow): UnitSpec => ({ unit: a.unit, currency: a.currency })

/** A number input with its unit shown inside the field: "35 %", "660 USD". */
function UnitInput({ suffix, className, ...props }: ComponentProps<typeof Input> & { suffix: string }) {
  return (
    <div className="relative">
      <Input inputMode="decimal" autoComplete="off" className={cn(suffix && 'pr-12', className)} {...props} />
      {suffix && (
        <span aria-hidden className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-sm text-fg-muted">
          {suffix}
        </span>
      )}
    </div>
  )
}

function EditForm({
  estimateId,
  a,
  onDone,
  onConflict,
  onDirtyChange,
}: {
  estimateId: string
  a: AssumptionRow
  onDone: (saved: boolean) => void
  onConflict: () => void
  onDirtyChange: (dirty: boolean) => void
}) {
  const update = useUpdateAssumption(estimateId)
  const spec = specOf(a)
  const suffix = unitSuffix(spec)
  const {
    register,
    handleSubmit,
    setFocus,
    control,
    formState: { errors, isDirty },
  } = useForm<FormValues>({
    resolver: zodResolver(makeSchema(a.unit)),
    // Validate once a field is left, then on every change; low/base/high re-check each other.
    mode: 'onTouched',
    defaultValues: {
      low: trimZeros(a.range.low),
      base: trimZeros(a.range.base),
      high: trimZeros(a.range.high),
      rationale: a.rationale ?? '',
    },
  })

  useEffect(() => setFocus('low'), [setFocus])
  // The page asks before leaving while this is dirty (tab change, route change, reload).
  useEffect(() => onDirtyChange(isDirty), [isDirty, onDirtyChange])
  useEffect(() => () => onDirtyChange(false), [onDirtyChange])

  const submit = handleSubmit((v) => {
    update.mutate(
      { assumption: a, patch: { range: { low: v.low.trim(), base: v.base.trim(), high: v.high.trim() }, rationale: v.rationale.trim() } },
      {
        onSuccess: () => {
          toast.success(`${a.label} updated. Results recalculated.`)
          onDone(true)
        },
        onError: (e) => {
          if (isConflict(e)) onConflict()
        },
      },
    )
  })

  const rationale = useWatch({ control, name: 'rationale' }) ?? ''
  const field = (k: 'low' | 'base' | 'high', label: string) => (
    <Field id={`${a.id}-${k}`} label={label} error={errors[k]?.message} hint={`Now ${formatUnitValue(a.range[k], spec)}`}>
      <UnitInput suffix={suffix} {...register(k, { deps: ['low', 'base', 'high'] })} />
    </Field>
  )
  const saveError = update.isError && !isConflict(update.error) ? update.error : null
  return (
    <form
      onSubmit={submit}
      noValidate
      aria-label={`Editing ${a.label}`}
      onKeyDown={(e) => {
        if (e.key === 'Escape' && !update.isPending) {
          e.stopPropagation()
          onDone(false)
        }
      }}
      className="space-y-4 rounded-md bg-surface-muted p-3 sm:p-4"
    >
      <div>
        <div className="grid grid-cols-3 gap-2 sm:gap-3">
          {field('low', 'Low')}
          {field('base', 'Base')}
          {field('high', 'High')}
        </div>
        {unitHint(spec) && <p className="mt-1.5 text-xs text-fg-subtle">{unitHint(spec)} Low must not exceed base, and base must not exceed high.</p>}
      </div>
      <Field
        id={`${a.id}-rationale`}
        label="Rationale"
        hint="Why is this range right? It is kept in the audit trail."
        error={errors.rationale?.message}
        aside={`${rationale.length}/${RATIONALE_MAX}`}
      >
        <Textarea rows={3} {...register('rationale')} />
      </Field>
      {saveError && (
        <Callout tone="danger" role="alert" title="Could not save this assumption.">
          {saveError.message || 'Please try again.'}
        </Callout>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" loading={update.isPending} disabled={!isDirty}>
          {update.isPending ? 'Saving…' : 'Save'}
        </Button>
        <Button variant="secondary" disabled={update.isPending} onClick={() => onDone(false)}>
          Cancel
        </Button>
      </div>
    </form>
  )
}

export default function AssumptionEditor({
  estimateId,
  canEdit,
  onDirtyChange,
}: {
  estimateId: string
  canEdit: boolean
  /** Reports whether a form holds unsaved edits, so the page can guard tab and route changes. */
  onDirtyChange?: (dirty: boolean) => void
}) {
  const qc = useQueryClient()
  const q = useQuery({
    queryKey: assumptionsKey(estimateId),
    queryFn: async ({ signal }) => (await getAssumptions(estimateId, signal)) ?? [],
  })
  const [editing, setEditing] = useState<string | null>(null)
  const [conflict, setConflict] = useState(false)
  // Unsaved edits: the form reports its dirty state; leaving while dirty asks first.
  const dirty = useRef(false)
  const [leaveTo, setLeaveTo] = useState<{ next: string | null } | null>(null)
  const returnFocusTo = useRef<string | null>(null)
  // Leaving the tab unmounts the form (and its own report); make sure the page is not left marked dirty.
  useEffect(() => () => onDirtyChange?.(false), [onDirtyChange])
  const setDirty = useCallback(
    (d: boolean) => {
      dirty.current = d
      onDirtyChange?.(d)
    },
    [onDirtyChange],
  )

  const go = (next: string | null) => {
    if (editing && next === null) returnFocusTo.current = editing
    dirty.current = false
    setEditing(next)
  }
  const request = (next: string | null) => (dirty.current ? setLeaveTo({ next }) : go(next))

  // After the form closes the Edit button is back: put keyboard focus on it.
  useEffect(() => {
    if (editing !== null || !returnFocusTo.current) return
    document.getElementById(`edit-${returnFocusTo.current}`)?.focus()
    returnFocusTo.current = null
  }, [editing])

  // After a version conflict the form stays open with what the person typed, and the list reloads
  // so the next save carries the server's current version (and the "Now" hints show its values).
  const onConflict = () => {
    setConflict(true)
    void Promise.all([qc.invalidateQueries({ queryKey: assumptionsKey(estimateId) }), qc.invalidateQueries({ queryKey: estimateKey(estimateId) })])
  }
  return (
    <section aria-labelledby="as-h" className="space-y-3">
      <div className="space-y-1">
        <h2 id="as-h" className="text-lg">
          Assumptions
        </h2>
        <p className="max-w-prose text-sm text-fg-muted">
          The judgement calls behind the numbers. {canEdit ? 'Edit a range to recalculate the results.' : 'Only the estimate owner or an admin can change them.'}
        </p>
      </div>
      {q.isPending ? (
        <div role="status" className="space-y-3">
          <span className="sr-only">Loading assumptions…</span>
          {[0, 1].map((i) => (
            <div key={i} aria-hidden className="space-y-3 rounded-lg border border-border bg-surface p-4">
              <Skeleton className="h-5 w-48" />
              <Skeleton className="h-12 w-full max-w-md" />
              <Skeleton className="h-4 w-2/3" />
            </div>
          ))}
        </div>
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
          Could not load assumptions.
        </Callout>
      ) : !q.data.length ? (
        <EmptyState title="No assumptions" description="This estimate was calculated without any adjustable assumptions." />
      ) : (
        <ul className="space-y-3">
          {q.data.map((raw) => {
            const a = raw as AssumptionRow
            const spec = specOf(a)
            const isEditing = editing === a.id
            const sources = a.supporting_fact_ids?.length ?? 0
            return (
              <li
                key={a.id}
                id={`assumption-${a.id}`}
                tabIndex={-1}
                className="scroll-mt-topbar-tabs rounded-lg focus:outline-2 focus:outline-offset-2 focus:outline-focus"
              >
                <Card
                  titleAs="h3"
                  title={a.label}
                  actions={
                    canEdit && !isEditing ? (
                      <Button id={`edit-${a.id}`} variant="secondary" size="sm" onClick={() => request(a.id)} aria-label={`Edit ${a.label}`}>
                        <Pencil aria-hidden />
                        Edit
                      </Button>
                    ) : undefined
                  }
                >
                  {isEditing ? (
                    <EditForm
                      key={a.id}
                      estimateId={estimateId}
                      a={a}
                      onDone={(saved) => (saved ? go(null) : request(null))}
                      onConflict={onConflict}
                      onDirtyChange={setDirty}
                    />
                  ) : (
                    <>
                      <RangeStrip range={a.range} format={(v) => formatUnitValue(v, spec)} variant="tiles" className="max-w-lg" />
                      {a.rationale && <p className="mt-3 text-sm text-fg-muted">{a.rationale}</p>}
                      {(a.origin === 'user' || a.version > 1 || sources > 0) && (
                        <p className="mt-3 flex flex-wrap items-center gap-2 text-xs text-fg-subtle">
                          {a.origin === 'user' && (
                            <Badge tone="info" title="Edited by a user">
                              Edited
                            </Badge>
                          )}
                          {a.version > 1 && (
                            <Badge title={`Version ${a.version}: every edit creates a new version`}>
                              <span aria-hidden>v{a.version}</span>
                              <span className="sr-only">Version {a.version}</span>
                            </Badge>
                          )}
                          {sources > 0 && (
                            <span>
                              Backed by {sources} {sources === 1 ? 'source' : 'sources'}
                            </span>
                          )}
                        </p>
                      )}
                    </>
                  )}
                </Card>
              </li>
            )
          })}
        </ul>
      )}
      <Dialog
        open={conflict}
        onOpenChange={setConflict}
        title="This assumption changed"
        description="Someone else saved a newer version while you were editing. The latest values are loaded and what you typed is still in the form. Check it, then save again."
        footer={<Button onClick={() => setConflict(false)}>Review my changes</Button>}
      />
      <ConfirmDialog
        open={leaveTo !== null}
        onOpenChange={(o) => !o && setLeaveTo(null)}
        title="Discard your changes?"
        description="You have edits to this assumption that are not saved. If you leave now they will be lost."
        confirmLabel="Discard changes"
        cancelLabel="Keep editing"
        tone="danger"
        onConfirm={() => {
          const next = leaveTo?.next ?? null
          setLeaveTo(null)
          go(next)
        }}
      />
    </section>
  )
}
