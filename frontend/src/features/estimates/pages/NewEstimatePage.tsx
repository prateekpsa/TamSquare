import { CheckCircle2, ListChecks, Search, ShieldCheck } from 'lucide-react'
import { useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import { ApiError } from '../../../api/client'
import { createEstimate } from '../../../api/estimates'
import { usePermissions } from '../../../auth/usePermissions'
import { PageHeader } from '../../../components/layout/PageHeader'
import { Callout, Card } from '../../../components/ui'
import { QuestionForm } from '../components/QuestionForm'
import { clearQuestionDraft, QUESTION_DRAFT_KEY } from '../questionDraft'
import type { QuestionValues } from '../schemas'

const uuid = () =>
  globalThis.crypto?.randomUUID?.() ??
  'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16)
  })

const NEXT_STEPS = [
  { icon: Search, title: 'We read the question', text: 'The product, buyers, region and year are pulled out and checked.' },
  { icon: ListChecks, title: 'You confirm industry codes', text: 'We propose the codes to size against. You approve or change them.' },
  { icon: ShieldCheck, title: 'You get a traceable range', text: 'TAM, SAM and SOM, with every figure tied to a source or an assumption.' },
] as const

function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 429) return 'You have reached the estimate limit. Try again later.'
    const d = e.details
    if (d && typeof d === 'object' && 'question' in d) {
      const q = (d as { question?: unknown }).question
      const first = Array.isArray(q) ? q[0] : q
      if (typeof first === 'string' && first) return first
    }
    return e.message
  }
  if (e instanceof TypeError) return 'Could not reach the server. Check your connection and try again.'
  return e instanceof Error && e.message ? e.message : 'Could not create the estimate.'
}

export default function NewEstimatePage() {
  const navigate = useNavigate()
  const { has } = usePermissions()
  const [error, setError] = useState<string | null>(null)
  // Same payload → same Idempotency-Key, so a retried or double submit creates one estimate.
  const keyRef = useRef<{ payload: string; key: string } | null>(null)

  const submit = async (values: QuestionValues) => {
    const payload = JSON.stringify(values)
    if (keyRef.current?.payload !== payload) keyRef.current = { payload, key: uuid() }
    setError(null)
    try {
      const created = await createEstimate(values, keyRef.current.key)
      clearQuestionDraft(QUESTION_DRAFT_KEY)
      navigate(`/estimates/${created.id}`)
    } catch (e) {
      if (e instanceof ApiError && e.status < 500) keyRef.current = null
      // Shown inline beside the Send button; a toast as well would say it twice.
      setError(errorMessage(e))
    }
  }

  return (
    // Header and form share one column, so their left edges line up.
    <div className="mx-auto w-full max-w-dialog-wide">
      <PageHeader
        title="New estimate"
        description="Ask a market-sizing question: the product, who buys it, where, and the year. I will propose industry codes for you to confirm, then build a traceable TAM, SAM and SOM."
      />
      <div className="space-y-6">
        <Card className="p-4 sm:p-6">
          {has('estimate.create') ? (
            <QuestionForm onSubmit={submit} error={error} draftKey={QUESTION_DRAFT_KEY} autoFocus />
          ) : (
            <Callout tone="warning">Your role can view estimates but not create them.</Callout>
          )}
        </Card>

        <section aria-labelledby="next-heading" className="px-1">
          <h2 id="next-heading" className="mb-3 flex items-center gap-2 text-sm font-semibold text-fg-heading">
            <CheckCircle2 aria-hidden className="size-4 text-primary" />
            What happens next
          </h2>
          <ol className="grid gap-4 sm:grid-cols-3">
            {NEXT_STEPS.map(({ icon: Icon, title, text }, i) => (
              <li key={title} className="flex gap-3">
                <span
                  aria-hidden
                  className="inline-flex size-8 shrink-0 items-center justify-center rounded-full bg-surface-brand text-primary [&_svg]:size-4"
                >
                  <Icon />
                </span>
                <div className="min-w-0">
                  <p className="text-sm font-medium text-fg">
                    <span className="sr-only">Step {i + 1}: </span>
                    {title}
                  </p>
                  <p className="text-xs text-fg-muted">{text}</p>
                </div>
              </li>
            ))}
          </ol>
        </section>
      </div>
    </div>
  )
}
