import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, type ReactNode } from 'react'
import { Controller, useForm, useWatch, type Control, type UseFormSetFocus } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'
import { createPublishedFigure } from '../../../api/facts'
import { usePermissions } from '../../../auth/usePermissions'
import { Button, Callout, Checkbox, cn, ConfirmDialog, Dialog, Field, Input, Select, Textarea } from '../../../components/ui'
import { formatUnitValue } from '../../estimates/components/valueFormat'
import { estimateKeys } from '../../estimates/queryKeys'

const req = (what: string, max: number) =>
  z.string().trim().min(1, `Enter ${what}.`).max(max, `Use at most ${max} characters.`)
/** Today as YYYY-MM-DD in the user's own time zone (what a date input uses). */
const today = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
const fields = z.object({
  publisher: req('the publisher', 200),
  title: req('the report title', 500),
  publication_date: z
    .string()
    .regex(/^\d{4}-\d{2}-\d{2}$/, 'Pick the publication date.')
    .refine((d) => d <= today(), 'The publication date cannot be in the future.'),
  url: z
    .string()
    .trim()
    .url('Enter a full link, for example https://example.com/report.')
    .refine((u) => u.startsWith('https://'), 'The link must start with https://.'),
  method_disclosed: z.boolean(),
  method_notes: z.string().max(2000, 'Use at most 2000 characters.'),
  label: req('a label for the figure', 300),
  value: z
    .string()
    .trim()
    .regex(/^\d+(\.\d+)?$/, 'Enter the value as a plain number, without separators or suffixes such as M.')
    .refine((v) => Number(v) > 0, 'The value must be greater than 0.'),
  unit: z.enum(['money', 'count', 'percent']),
  currency: z.string().trim(),
  period_label: req('the period the figure covers', 40),
  geography: req('a geography code', 20),
  quote: req('the quote that states the figure', 2000),
  page_ref: z.string().max(40, 'Use at most 40 characters.'),
})
const schema = fields.superRefine((v, ctx) => {
  if (v.unit === 'money' && !v.currency) ctx.addIssue({ code: 'custom', path: ['currency'], message: 'Enter the currency for a money value.' })
  else if (v.unit === 'money' && !/^[A-Z]{3}$/.test(v.currency))
    ctx.addIssue({ code: 'custom', path: ['currency'], message: 'Use a three-letter currency code, for example USD.' })
  if (v.unit === 'percent' && /^\d+(\.\d+)?$/.test(v.value) && Number(v.value) > 100)
    ctx.addIssue({ code: 'custom', path: ['value'], message: 'A percentage must be between 0 and 100.' })
})
type Values = z.infer<typeof schema>

const TITLE = 'Add a published figure'
const QUOTE_MAX = 2000

/** A small group of related fields with a visible heading. */
function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <fieldset className="grid gap-4 sm:grid-cols-2">
      <legend className="mb-1 font-heading text-sm font-semibold text-fg-heading">{title}</legend>
      {children}
    </fieldset>
  )
}

/** Moves focus to the first field when the dialog opens (it mounts with the dialog content, so this runs once per open). */
function FocusOnMount({ setFocus }: { setFocus: UseFormSetFocus<Values> }) {
  useEffect(() => setFocus('publisher'), [setFocus])
  return null
}

/** "Reads as USD 412M": a check that the number was typed in the units intended. */
function ValuePreview({ control }: { control: Control<Values> }) {
  const [value, unit, currency] = useWatch({ control, name: ['value', 'unit', 'currency'] })
  if (!value || !/^\d+(\.\d+)?$/.test(value.trim()) || Number(value) <= 0) return null
  return <>Reads as {formatUnitValue(value.trim(), { unit, currency: unit === 'money' ? currency?.trim().toUpperCase() : null }, 'compact')}.</>
}

export interface PublishedFigureFormProps {
  /** The estimate on screen: its comparison table is refreshed once the figure is saved. */
  estimateId?: string
  onCreated?: () => void
  /** When given, the form renders inside a Dialog controlled by these props; otherwise inline. */
  open?: boolean
  onOpenChange?(open: boolean): void
}

const FORM_ID = 'pf-form'

export default function PublishedFigureForm({ estimateId, onCreated, open, onOpenChange }: PublishedFigureFormProps) {
  const inDialog = open !== undefined
  const qc = useQueryClient()
  const { isAdmin, roles } = usePermissions()
  const {
    register,
    control,
    handleSubmit,
    reset,
    setError,
    setFocus,
    formState: { errors, isDirty },
  } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { unit: 'money', currency: 'USD', method_disclosed: false, method_notes: '', page_ref: '' },
  })
  const unit = useWatch({ control, name: 'unit' })
  const quote = useWatch({ control, name: 'quote' }) ?? ''
  const [discarding, setDiscarding] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  const m = useMutation({
    mutationFn: (v: Values) =>
      createPublishedFigure({
        report: { publisher: v.publisher, title: v.title, publication_date: v.publication_date, url: v.url, method_disclosed: v.method_disclosed, method_notes: v.method_notes },
        figure: {
          label: v.label,
          value: v.value,
          unit: v.unit,
          currency: v.unit === 'money' ? v.currency : null,
          period_label: v.period_label,
          geography: v.geography,
          quote: v.quote,
          page_ref: v.page_ref,
        },
      }),
    onSuccess: () => {
      toast.success('Published figure added.')
      if (estimateId) void qc.invalidateQueries({ queryKey: estimateKeys.detail(estimateId) })
      reset()
      setFormError(null)
      onCreated?.()
      onOpenChange?.(false)
    },
    onError: (e: Error) => {
      // 400 validation_error: details may be flat or nested under report/figure.
      const det = (e as { details?: unknown }).details
      let mapped = 0
      if (det && typeof det === 'object') {
        const d = det as Record<string, unknown>
        const flat = { ...d, ...(d.report as object), ...(d.figure as object) } as Record<string, unknown>
        for (const [k, v] of Object.entries(flat))
          if (k in fields.shape) {
            setError(k as keyof Values, { message: Array.isArray(v) ? String(v[0]) : String(v) }, { shouldFocus: mapped === 0 })
            mapped++
          }
      }
      // Field problems show beside their fields; anything else shows once, above the buttons.
      setFormError(mapped ? null : e.message || 'Could not add the figure. Try again.')
    },
  })
  if (!(isAdmin || roles.includes('analyst'))) return null
  const err = (k: keyof Values) => errors[k]?.message as string | undefined

  const close = () => {
    reset()
    setFormError(null)
    onOpenChange?.(false)
  }
  // Closing a half-filled form (Cancel, Escape, the overlay or the X) asks first.
  const requestClose = () => (isDirty && !m.isPending ? setDiscarding(true) : close())

  const actions = (
    <>
      {inDialog && (
        <Button variant="secondary" disabled={m.isPending} onClick={requestClose}>
          Cancel
        </Button>
      )}
      <Button type="submit" form={FORM_ID} loading={m.isPending}>
        {m.isPending ? 'Adding…' : 'Add figure'}
      </Button>
    </>
  )

  const form = (
    <form
      id={FORM_ID}
      onSubmit={handleSubmit((v) => {
        setFormError(null)
        m.mutate(v)
      })}
      noValidate
      aria-label={TITLE}
      className={cn('space-y-5', !inDialog && 'rounded-lg border border-border bg-surface p-4')}
    >
      {inDialog && <FocusOnMount setFocus={setFocus} />}
      <fieldset disabled={m.isPending} className="min-w-0 space-y-5">
        <p className="text-xs text-fg-muted">Fields marked * are required.</p>
        <Group title="The report">
          <Field label="Publisher" id="pf-publisher" required error={err('publisher')} hint="Who published it, e.g. Gartner.">
            <Input autoComplete="off" {...register('publisher')} />
          </Field>
          <Field label="Report title" id="pf-title" required error={err('title')}>
            <Input autoComplete="off" {...register('title')} />
          </Field>
          <Field label="Publication date" id="pf-publication_date" required error={err('publication_date')}>
            <Input type="date" max={today()} {...register('publication_date')} />
          </Field>
          <Field label="Report URL" id="pf-url" required error={err('url')} hint="A link to the report; it must start with https://.">
            <Input type="url" inputMode="url" autoComplete="off" placeholder="https://" {...register('url')} />
          </Field>
          <Controller
            control={control}
            name="method_disclosed"
            render={({ field }) => (
              <Checkbox className="sm:col-span-2" checked={field.value} onCheckedChange={field.onChange} label="The report discloses its method" />
            )}
          />
          <Field label="Method notes" id="pf-method_notes" error={err('method_notes')} hint="Optional. How the publisher arrived at the figure." className="sm:col-span-2">
            <Textarea rows={2} {...register('method_notes')} />
          </Field>
        </Group>
        <Group title="The figure">
          <Field label="Figure label" id="pf-label" required error={err('label')} hint="What the number measures, e.g. Global cloud accounting market." className="sm:col-span-2">
            <Input autoComplete="off" {...register('label')} />
          </Field>
          <Field label="Unit" id="pf-unit" required>
            <Select {...register('unit')}>
              <option value="money">Money</option>
              <option value="count">Count</option>
              <option value="percent">Percent</option>
            </Select>
          </Field>
          {unit === 'money' ? (
            <Field label="Currency" id="pf-currency" required error={err('currency')} hint="Three-letter code, e.g. USD.">
              <Input
                autoComplete="off"
                maxLength={3}
                className="uppercase"
                {...register('currency', { setValueAs: (v) => String(v ?? '').trim().toUpperCase() })}
              />
            </Field>
          ) : (
            <div className="hidden sm:block" aria-hidden />
          )}
          <Field
            label="Value"
            id="pf-value"
            required
            error={err('value')}
            hint={
              <>
                The full number, e.g. 412000000 rather than 412M. <ValuePreview control={control} />
              </>
            }
          >
            <Input inputMode="decimal" autoComplete="off" {...register('value')} />
          </Field>
          <Field label="Period" id="pf-period_label" required error={err('period_label')} hint="The year or period it covers, e.g. 2025.">
            <Input autoComplete="off" {...register('period_label')} />
          </Field>
          <Field label="Geography code" id="pf-geography" required error={err('geography')} hint="e.g. US, DE or EU.">
            <Input autoComplete="off" {...register('geography')} />
          </Field>
          <Field label="Page reference" id="pf-page_ref" error={err('page_ref')} hint="Optional, e.g. p. 14.">
            <Input autoComplete="off" {...register('page_ref')} />
          </Field>
          <Field
            label="Quote containing the value"
            id="pf-quote"
            required
            error={err('quote')}
            hint="Paste the sentence or table row that states the figure, word for word."
            aside={`${quote.length}/${QUOTE_MAX}`}
            className="sm:col-span-2"
          >
            <Textarea rows={3} {...register('quote')} />
          </Field>
        </Group>
      </fieldset>
      {formError && (
        <Callout tone="danger" role="alert" title="Could not add the figure.">
          {formError}
        </Callout>
      )}
      {!inDialog && <div className="flex flex-wrap justify-end gap-2">{actions}</div>}
    </form>
  )

  if (!inDialog) return form
  return (
    <>
      <Dialog
        open={open}
        onOpenChange={(o) => (o ? onOpenChange?.(true) : requestClose())}
        size="wide"
        busy={m.isPending}
        footer={actions}
        title={TITLE}
        description="Record a figure from a published report so estimates can be compared with it."
      >
        {form}
      </Dialog>
      <ConfirmDialog
        open={discarding}
        onOpenChange={setDiscarding}
        title="Discard this figure?"
        description="What you have typed will be lost."
        confirmLabel="Discard"
        cancelLabel="Keep editing"
        tone="danger"
        onConfirm={() => {
          setDiscarding(false)
          close()
        }}
      />
    </>
  )
}
