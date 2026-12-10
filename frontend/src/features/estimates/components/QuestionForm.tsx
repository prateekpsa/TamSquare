import { zodResolver } from '@hookform/resolvers/zod'
import { SendHorizontal } from 'lucide-react'
import { useRef } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { Button } from '../../../components/ui/Button'
import { CONFIDENTIALITY_OPTIONS, questionSchema, type QuestionValues } from '../schemas'

/** Chat-style question input. Blocks a second submit until the first settles. */
export function QuestionForm({
  onSubmit,
  disabled = false,
}: {
  onSubmit(values: QuestionValues): Promise<unknown>
  disabled?: boolean
}) {
  const lock = useRef(false)
  const {
    register,
    handleSubmit,
    control,
    formState: { errors, isSubmitting },
  } = useForm<QuestionValues>({
    resolver: zodResolver(questionSchema),
    defaultValues: { question: '', confidentiality: 'internal' },
  })
  const busy = disabled || isSubmitting
  const length = useWatch({ control, name: 'question' })?.length ?? 0

  // oxlint-disable-next-line react/refs -- lock is read in the submit handler, not during render
  const submit = handleSubmit(async (values) => {
    if (lock.current) return
    lock.current = true
    try {
      await onSubmit(values)
    } finally {
      lock.current = false
    }
  })

  return (
    <form onSubmit={submit} noValidate className="space-y-2" aria-label="Ask a market-sizing question">
      <div className="flex items-end gap-2 rounded-xl border border-slate-300 bg-white p-2 focus-within:outline-2 focus-within:outline-slate-900">
        <label htmlFor="question" className="sr-only">
          Question
        </label>
        <textarea
          id="question"
          rows={3}
          placeholder="e.g. TAM for veterinary practice-management software in India and the US, 2026"
          aria-invalid={!!errors.question}
          aria-describedby="question-help"
          className="min-h-20 flex-1 resize-y border-0 p-2 text-sm outline-none"
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              void submit()
            }
          }}
          {...register('question')}
        />
        <Button type="submit" loading={busy} aria-label="Send question">
          {!busy && <SendHorizontal className="size-4" aria-hidden />}
          Send
        </Button>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
        <span className="flex items-center gap-2">
          <label htmlFor="confidentiality">Confidentiality</label>
          <select id="confidentiality" className="rounded border border-slate-300 px-2 py-1 text-xs" {...register('confidentiality')}>
            {CONFIDENTIALITY_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </span>
        <span id="question-help">
          {errors.question ? (
            <span role="alert" className="text-red-600">
              {errors.question.message}
            </span>
          ) : (
            `${length}/2000 · Enter to send, Shift+Enter for a new line`
          )}
        </span>
      </div>
    </form>
  )
}
