import { zodResolver } from '@hookform/resolvers/zod'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import Decimal from 'decimal.js'
import { Dialog } from 'radix-ui'
import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'
import { getAssumptions } from '../../../api/results'
import type { Assumption } from '../../../api/types'
import { assumptionsKey, useUpdateAssumption } from '../hooks/useUpdateAssumption'
import { estimateKey } from '../hooks/useEstimate'

const NUM = /^-?\d+(\.\d+)?$/
const num = z.string().trim().regex(NUM, 'Enter a number')

function makeSchema(unit: string) {
  return z
    .object({ low: num, base: num, high: num, rationale: z.string().trim().min(10, 'At least 10 characters').max(2000, 'At most 2000 characters') })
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

const trim = (s: string) => (s.includes('.') ? s.replace(/\.?0+$/, '') : s)

const errStatus = (e: unknown) => (e as { status?: number } | null)?.status

function EditForm({ estimateId, a, onDone, onConflict }: { estimateId: string; a: Assumption; onDone: () => void; onConflict: () => void }) {
  const update = useUpdateAssumption(estimateId)
  const { register, handleSubmit, formState: { errors } } = useForm<FormValues>({
    resolver: zodResolver(makeSchema(a.unit)),
    defaultValues: { low: trim(a.range.low), base: trim(a.range.base), high: trim(a.range.high), rationale: a.rationale ?? '' },
  })
  const submit = handleSubmit((v) =>
    update.mutate(
      { assumption: a, patch: { range: { low: v.low.trim(), base: v.base.trim(), high: v.high.trim() }, rationale: v.rationale.trim() } },
      {
        onSuccess: () => { toast.success('Assumption updated; results recalculated.'); onDone() },
        onError: (e) => (errStatus(e) === 412 ? onConflict() : toast.error((e as Error).message || 'Could not save the assumption.')),
      },
    ),
  )
  const field = (k: 'low' | 'base' | 'high', label: string) => (
    <div>
      <label htmlFor={`${a.id}-${k}`} className="block text-xs font-medium">{label}{a.unit === 'percent' ? ' (%)' : ''}</label>
      <input id={`${a.id}-${k}`} inputMode="decimal" aria-invalid={!!errors[k]} aria-describedby={errors[k] ? `${a.id}-${k}-err` : undefined} className="w-28 rounded border px-2 py-1" {...register(k)} />
      {errors[k] && <p id={`${a.id}-${k}-err`} className="text-xs text-red-800">{errors[k]?.message}</p>}
    </div>
  )
  return (
    <form onSubmit={submit} noValidate className="mt-2 space-y-2 rounded bg-gray-50 p-3">
      <div className="flex flex-wrap gap-3">{field('low', 'Low')}{field('base', 'Base')}{field('high', 'High')}</div>
      <div>
        <label htmlFor={`${a.id}-rationale`} className="block text-xs font-medium">Rationale</label>
        <textarea id={`${a.id}-rationale`} rows={3} aria-invalid={!!errors.rationale} aria-describedby={errors.rationale ? `${a.id}-rationale-err` : undefined} className="w-full rounded border px-2 py-1" {...register('rationale')} />
        {errors.rationale && <p id={`${a.id}-rationale-err`} className="text-xs text-red-800">{errors.rationale.message}</p>}
      </div>
      <div className="flex gap-2">
        <button type="submit" disabled={update.isPending} className="rounded bg-blue-700 px-3 py-1 text-white disabled:opacity-60">{update.isPending ? 'Saving…' : 'Save'}</button>
        <button type="button" onClick={onDone} className="rounded border px-3 py-1">Cancel</button>
      </div>
    </form>
  )
}

export default function AssumptionEditor({ estimateId, canEdit }: { estimateId: string; canEdit: boolean }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: assumptionsKey(estimateId), queryFn: ({ signal }) => getAssumptions(estimateId, signal) })
  const [editing, setEditing] = useState<string | null>(null)
  const [conflict, setConflict] = useState(false)
  const reload = async () => {
    setConflict(false)
    setEditing(null)
    await Promise.all([qc.invalidateQueries({ queryKey: assumptionsKey(estimateId) }), qc.invalidateQueries({ queryKey: estimateKey(estimateId) })])
  }
  return (
    <section aria-labelledby="as-h" className="space-y-2">
      <h2 id="as-h" className="text-lg font-semibold">Assumptions</h2>
      {q.isPending ? <p role="status">Loading assumptions…</p> : q.isError ? <p role="alert" className="text-red-800">Could not load assumptions.</p> : !q.data.length ? <p className="text-sm text-gray-700">No assumptions.</p> : (
        <ul className="space-y-2">
          {q.data.map((a) => (
            <li key={a.id} id={`assumption-${a.id}`} tabIndex={-1} className="rounded border bg-white p-3 focus:outline-2 focus:outline-blue-700">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p className="font-medium">{a.label}</p>
                  <p className="text-sm">Low {trim(a.range.low)} · Base {trim(a.range.base)} · High {trim(a.range.high)}{a.unit === 'percent' ? ' %' : ` ${a.unit}`}</p>
                  {a.rationale && <p className="text-sm text-gray-700">{a.rationale}</p>}
                  <p className="text-xs text-gray-600">Origin: {a.origin} · version {a.version}</p>
                </div>
                {canEdit && editing !== a.id && (
                  <button type="button" className="rounded border px-2 py-1 text-sm" onClick={() => setEditing(a.id)} aria-label={`Edit ${a.label}`}>Edit</button>
                )}
              </div>
              {editing === a.id && <EditForm estimateId={estimateId} a={a} onDone={() => setEditing(null)} onConflict={() => setConflict(true)} />}
            </li>
          ))}
        </ul>
      )}
      <Dialog.Root open={conflict} onOpenChange={setConflict}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 bg-black/40" />
          <Dialog.Content className="fixed left-1/2 top-1/2 w-[90vw] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-lg bg-white p-5 shadow-lg">
            <Dialog.Title className="text-lg font-semibold">This assumption changed</Dialog.Title>
            <Dialog.Description className="mt-2 text-sm text-gray-700">
              Someone else saved a newer version while you were editing. Reload to see the latest values, then apply your change again.
            </Dialog.Description>
            <div className="mt-4 flex justify-end gap-2">
              <Dialog.Close className="rounded border px-3 py-1">Close</Dialog.Close>
              <button type="button" className="rounded bg-blue-700 px-3 py-1 text-white" onClick={reload}>Reload</button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </section>
  )
}
