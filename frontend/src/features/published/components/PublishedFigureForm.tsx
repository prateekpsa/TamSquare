import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'
import { createPublishedFigure } from '../../../api/facts'
import { usePermissions } from '../../../auth/usePermissions'

const req = (max: number) => z.string().trim().min(1, 'Required').max(max)
const fields = z.object({
  publisher: req(200),
  title: req(500),
  publication_date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/, 'Pick a date'),
  url: z.string().trim().url('Enter a URL').refine((u) => u.startsWith('https://'), 'Must start with https://'),
  method_disclosed: z.boolean(),
  method_notes: z.string().max(2000),
  label: req(300),
  value: z.string().trim().regex(/^\d+(\.\d+)?$/, 'Enter a number without separators'),
  unit: z.enum(['money', 'count', 'percent']),
  currency: z.string().trim().regex(/^([A-Z]{3})?$/, 'Three-letter code, e.g. USD'),
  period_label: req(40),
  geography: req(20),
  quote: req(2000),
  page_ref: z.string().max(40),
})
const schema = fields.refine((v) => v.unit !== 'money' || v.currency, { path: ['currency'], message: 'Required for money values' })
type Values = z.infer<typeof schema>

const FIELDS: { k: keyof Values; label: string; type?: string }[] = [
  { k: 'publisher', label: 'Publisher' }, { k: 'title', label: 'Report title' },
  { k: 'publication_date', label: 'Publication date', type: 'date' }, { k: 'url', label: 'Report URL', type: 'url' },
  { k: 'label', label: 'Figure label' }, { k: 'value', label: 'Value' },
  { k: 'currency', label: 'Currency' }, { k: 'period_label', label: 'Period' },
  { k: 'geography', label: 'Geography code' }, { k: 'page_ref', label: 'Page reference' },
]

export default function PublishedFigureForm({ onCreated }: { onCreated?: () => void }) {
  const { isAdmin, roles } = usePermissions()
  const { register, handleSubmit, reset, setError, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { unit: 'money', currency: 'USD', method_disclosed: false, method_notes: '', page_ref: '' },
  })
  const m = useMutation({
    mutationFn: (v: Values) =>
      createPublishedFigure({
        report: { publisher: v.publisher, title: v.title, publication_date: v.publication_date, url: v.url, method_disclosed: v.method_disclosed, method_notes: v.method_notes },
        figure: { label: v.label, value: v.value, unit: v.unit, currency: v.currency || null, period_label: v.period_label, geography: v.geography, quote: v.quote, page_ref: v.page_ref },
      }),
    onSuccess: () => { toast.success('Published figure added.'); reset(); onCreated?.() },
    onError: (e: Error) => {
      // 400 validation_error: details may be flat or nested under report/figure.
      const det = (e as { details?: unknown }).details
      let mapped = false
      if (det && typeof det === 'object') {
        const d = det as Record<string, unknown>
        const flat = { ...d, ...(d.report as object), ...(d.figure as object) } as Record<string, unknown>
        for (const [k, v] of Object.entries(flat))
          if (k in fields.shape) {
            setError(k as keyof Values, { message: Array.isArray(v) ? String(v[0]) : String(v) })
            mapped = true
          }
      }
      toast.error(mapped ? 'Please fix the highlighted fields.' : e.message || 'Could not add the figure.')
    },
  })
  if (!(isAdmin || roles.includes('analyst'))) return null
  const err = (k: keyof Values) => errors[k] && <p id={`pf-${k}-err`} className="text-xs text-red-800">{errors[k]?.message as string}</p>
  const aria = (k: keyof Values) => ({ 'aria-invalid': !!errors[k], 'aria-describedby': errors[k] ? `pf-${k}-err` : undefined })
  return (
    <form onSubmit={handleSubmit((v) => m.mutate(v))} noValidate className="grid gap-2 rounded border bg-gray-50 p-3 sm:grid-cols-2" aria-label="Add a published figure">
      {FIELDS.map(({ k, label, type }) => (
        <div key={k}>
          <label htmlFor={`pf-${k}`} className="block text-xs font-medium">{label}</label>
          <input id={`pf-${k}`} type={type ?? 'text'} className="w-full rounded border px-2 py-1" {...aria(k)} {...register(k)} />
          {err(k)}
        </div>
      ))}
      <div>
        <label htmlFor="pf-unit" className="block text-xs font-medium">Unit</label>
        <select id="pf-unit" className="w-full rounded border px-2 py-1" {...register('unit')}>
          <option value="money">Money</option><option value="count">Count</option><option value="percent">Percent</option>
        </select>
      </div>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" {...register('method_disclosed')} /> The report discloses its method</label>
      <div className="sm:col-span-2">
        <label htmlFor="pf-quote" className="block text-xs font-medium">Quote containing the value</label>
        <textarea id="pf-quote" rows={2} className="w-full rounded border px-2 py-1" {...aria('quote')} {...register('quote')} />
        {err('quote')}
      </div>
      <div className="sm:col-span-2">
        <label htmlFor="pf-method_notes" className="block text-xs font-medium">Method notes</label>
        <textarea id="pf-method_notes" rows={2} className="w-full rounded border px-2 py-1" {...register('method_notes')} />
      </div>
      <button type="submit" disabled={m.isPending} className="rounded bg-blue-700 px-3 py-1 text-white disabled:opacity-60 sm:col-span-2 sm:justify-self-start">
        {m.isPending ? 'Adding…' : 'Add figure'}
      </button>
    </form>
  )
}
