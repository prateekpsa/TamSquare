import { useMutation } from '@tanstack/react-query'
import Decimal from 'decimal.js'
import { useState, type FormEvent } from 'react'
import { toast } from 'sonner'
import { putSamSegments, putSomSettings, type SamSegment, type SomSettings } from '../../../api/results'
import type { Range } from '../../../api/types'
import { useApplyRevision } from '../hooks/useEstimate'

const DIMENSIONS: Seg['dimension'][] = ['geography', 'size_class', 'industry_code', 'channel', 'custom']
const NUM = /^\d+(\.\d+)?$/
const rangeError = (r: Range) =>
  ![r.low, r.base, r.high].every((s) => NUM.test(s))
    ? 'Enter non-negative numbers'
    : new Decimal(r.low).gt(r.base) || new Decimal(r.base).gt(r.high)
      ? 'Low must not exceed base, and base must not exceed high'
      : null

function RangeFields({ id, label, value, onChange }: { id: string; label: string; value: Range; onChange: (r: Range) => void }) {
  return (
    <fieldset className="space-y-1">
      <legend className="text-sm font-medium">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {(['low', 'base', 'high'] as const).map((k) => (
          <label key={k} htmlFor={`${id}-${k}`} className="text-xs">
            {k[0].toUpperCase() + k.slice(1)}
            <input id={`${id}-${k}`} inputMode="decimal" className="ml-1 w-24 rounded border px-2 py-1" value={value[k]} onChange={(e) => onChange({ ...value, [k]: e.target.value.trim() })} />
          </label>
        ))}
      </div>
    </fieldset>
  )
}

type Seg = { dimension: SamSegment['dimension']; values: string }

export default function SamSomSettings({ estimateId, currency }: { estimateId: string; currency: string }) {
  const apply = useApplyRevision(estimateId)
  const [segs, setSegs] = useState<Seg[]>([{ dimension: 'geography', values: '' }])
  const [som, setSom] = useState({
    horizon_years: '3',
    share: { low: '1', base: '3', high: '6' },
    conversion_rate: { low: '5', base: '10', high: '15' },
    revenue_per_customer: { low: '', base: '', high: '' },
  })
  const [somError, setSomError] = useState<string | null>(null)
  const onOk = (d: Parameters<typeof apply>[0]) => { apply(d); toast.success('Settings saved; results recalculated.') }
  const onErr = (e: Error) => toast.error(e.message || 'Could not save settings.')
  const sam = useMutation({ mutationFn: (s: SamSegment[]) => putSamSegments(estimateId, s), onSuccess: onOk, onError: onErr })
  const somM = useMutation({ mutationFn: (s: SomSettings) => putSomSettings(estimateId, s), onSuccess: onOk, onError: onErr })

  const saveSam = (e: FormEvent) => {
    e.preventDefault()
    const segments = segs
      .map((s) => ({ dimension: s.dimension, values: s.values.split(',').map((v) => v.trim()).filter(Boolean) }))
      .filter((s) => s.values.length)
    sam.mutate(segments)
  }
  const saveSom = (e: FormEvent) => {
    e.preventDefault()
    const years = Number(som.horizon_years)
    const err = !Number.isInteger(years) || years < 1 || years > 10
      ? 'Horizon must be a whole number of years from 1 to 10'
      : rangeError(som.share) ?? rangeError(som.conversion_rate) ?? rangeError(som.revenue_per_customer)
    const pctErr = [som.share, som.conversion_rate].some((r) => [r.low, r.base, r.high].some((v) => NUM.test(v) && new Decimal(v).gt(100)))
    setSomError(err ?? (pctErr ? 'Percentages must be between 0 and 100' : null))
    if (err || pctErr) return
    somM.mutate({ ...som, horizon_years: years, revenue_per_customer: { ...som.revenue_per_customer, currency } })
  }

  return (
    <section aria-labelledby="samsom-h" className="grid gap-4 md:grid-cols-2">
      <h2 id="samsom-h" className="sr-only">SAM and SOM settings</h2>
      <form onSubmit={saveSam} className="space-y-2 rounded border bg-white p-3">
        <h3 className="font-semibold">SAM segments</h3>
        {segs.map((s, i) => (
          <div key={i} className="flex flex-wrap items-end gap-2">
            <label className="text-xs" htmlFor={`seg-dim-${i}`}>Dimension
              <select id={`seg-dim-${i}`} className="ml-1 rounded border px-1 py-1" value={s.dimension} onChange={(e) => setSegs(segs.map((x, j) => (j === i ? { ...x, dimension: e.target.value as Seg['dimension'] } : x)))}>
                {DIMENSIONS.map((d) => <option key={d} value={d}>{d.replace('_', ' ')}</option>)}
              </select>
            </label>
            <label className="grow text-xs" htmlFor={`seg-val-${i}`}>Values (comma separated)
              <input id={`seg-val-${i}`} className="ml-1 w-full rounded border px-2 py-1" value={s.values} onChange={(e) => setSegs(segs.map((x, j) => (j === i ? { ...x, values: e.target.value } : x)))} />
            </label>
            <button type="button" className="text-sm text-red-800 underline" onClick={() => setSegs(segs.filter((_, j) => j !== i))} aria-label={`Remove segment ${i + 1}`}>Remove</button>
          </div>
        ))}
        <div className="flex gap-2">
          <button type="button" className="rounded border px-2 py-1 text-sm" onClick={() => setSegs([...segs, { dimension: 'geography', values: '' }])}>Add segment</button>
          <button type="submit" disabled={sam.isPending} className="rounded bg-blue-700 px-3 py-1 text-sm text-white disabled:opacity-60">Save SAM</button>
        </div>
      </form>
      <form onSubmit={saveSom} className="space-y-2 rounded border bg-white p-3" noValidate>
        <h3 className="font-semibold">SOM settings</h3>
        <label htmlFor="som-years" className="block text-sm">Horizon (years)
          <input id="som-years" type="number" min={1} max={10} className="ml-2 w-20 rounded border px-2 py-1" value={som.horizon_years} onChange={(e) => setSom({ ...som, horizon_years: e.target.value })} />
        </label>
        <RangeFields id="som-share" label="Market share (%)" value={som.share} onChange={(share) => setSom({ ...som, share })} />
        <RangeFields id="som-conv" label="Conversion rate (%)" value={som.conversion_rate} onChange={(conversion_rate) => setSom({ ...som, conversion_rate })} />
        <RangeFields id="som-rev" label={`Revenue per customer (${currency})`} value={som.revenue_per_customer} onChange={(revenue_per_customer) => setSom({ ...som, revenue_per_customer })} />
        {somError && <p role="alert" className="text-sm text-red-800">{somError}</p>}
        <button type="submit" disabled={somM.isPending} className="rounded bg-blue-700 px-3 py-1 text-sm text-white disabled:opacity-60">Save SOM</button>
      </form>
    </section>
  )
}
