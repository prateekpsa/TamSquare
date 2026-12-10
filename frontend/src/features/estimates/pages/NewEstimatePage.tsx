import { useRef } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { ApiError } from '../../../api/client'
import { createEstimate } from '../../../api/estimates'
import { usePermissions } from '../../../auth/usePermissions'
import { QuestionForm } from '../components/QuestionForm'
import type { QuestionValues } from '../schemas'

const uuid = () =>
  globalThis.crypto?.randomUUID?.() ??
  'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16)
  })

export default function NewEstimatePage() {
  const navigate = useNavigate()
  const { has } = usePermissions()
  // Same payload → same Idempotency-Key, so a retried or double submit creates one estimate.
  const keyRef = useRef<{ payload: string; key: string } | null>(null)

  const submit = async (values: QuestionValues) => {
    const payload = JSON.stringify(values)
    if (keyRef.current?.payload !== payload) keyRef.current = { payload, key: uuid() }
    try {
      const created = await createEstimate(values, keyRef.current.key)
      navigate(`/estimates/${created.id}`)
    } catch (e) {
      if (e instanceof ApiError && e.status < 500) keyRef.current = null
      const msg =
        e instanceof ApiError && e.status === 429
          ? 'You have reached the estimate limit. Try again later.'
          : e instanceof ApiError && e.details && typeof e.details === 'object' && 'question' in e.details
            ? String((e.details as { question: string[] }).question[0])
            : e instanceof Error
              ? e.message
              : 'Could not create the estimate.'
      toast.error(msg)
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <h1 className="text-2xl font-semibold tracking-tight">New estimate</h1>
      <div className="max-w-xl rounded-xl rounded-tl-none bg-white p-4 text-sm text-slate-700 shadow-sm">
        Ask a market-sizing question: the product, who buys it, where, and the year. I will propose industry codes for
        you to confirm, then build a traceable TAM, SAM and SOM.
      </div>
      {has('estimate.create') ? (
        <QuestionForm onSubmit={submit} />
      ) : (
        <p className="text-sm text-slate-600">Your role can view estimates but not create them.</p>
      )}
    </div>
  )
}
