import { useMutation } from '@tanstack/react-query'
import { Dialog } from 'radix-ui'
import { useState } from 'react'
import { useParams } from 'react-router'
import { toast } from 'sonner'
import { cancelEstimate } from '../../../api/results'
import { useAuth } from '../../../auth/AuthProvider'
import { usePermissions } from '../../../auth/usePermissions'
import ExportMenu from '../../exports/components/ExportMenu'
import FactDrawer from '../../facts/components/FactDrawer'
import AssumptionEditor from '../components/AssumptionEditor'
import { CodeConfirmation } from '../components/CodeConfirmation'
import MethodTree from '../components/MethodTree'
import Narrative from '../components/Narrative'
import { ProgressTimeline } from '../components/ProgressTimeline'
import PublishedComparison from '../components/PublishedComparison'
import RangeChart from '../components/RangeChart'
import ResultCards from '../components/ResultCards'
import SamSomSettings from '../components/SamSomSettings'
import { useEstimate } from '../hooks/useEstimate'

const CANCELLABLE = new Set(['queued', 'parsing', 'awaiting_confirmation', 'running'])

function focusEl(id: string) {
  const el = document.getElementById(id)
  if (!el) return
  el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  el.focus({ preventScroll: true })
}

export default function EstimateDetailPage() {
  const { id = '' } = useParams()
  const q = useEstimate(id)
  const { isAdmin, roles } = usePermissions()
  const { user } = useAuth()
  const [factId, setFactId] = useState<string | null>(null)
  const [confirmCancel, setConfirmCancel] = useState(false)
  const cancel = useMutation({
    mutationFn: () => cancelEstimate(id),
    onSuccess: () => { toast.success('Estimate cancelled.'); void q.refetch() },
    onError: (e: Error) => toast.error(e.message || 'Could not cancel.'),
    onSettled: () => setConfirmCancel(false),
  })

  if (q.isPending) return <main className="p-4"><p role="status">Loading estimate…</p></main>
  if (q.isError)
    return (
      <main className="p-4">
        <p role="alert" className="text-red-800">Could not load this estimate. <button type="button" className="underline" onClick={() => q.refetch()}>Retry</button></p>
      </main>
    )
  const e = q.data
  // UI shaping only; the server enforces ownership (403).
  const isOwner = !!user && (!e.created_by || e.created_by.id === user.id)
  const canEdit = isAdmin || (roles.includes('analyst') && isOwner)
  const results = e.results ?? []

  const onRef = (ref: string) => {
    const [kind, rest = ''] = ref.split(':', 2)
    if (kind === 'fact') setFactId(rest)
    else if (kind === 'result') focusEl(`result-${rest.split('.')[0]}`)
    else if (kind === 'assumption') focusEl(`assumption-${rest}`)
  }

  return (
    <main className="mx-auto max-w-6xl space-y-6 p-4">
      <header className="space-y-2">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h1 className="text-2xl font-semibold">{e.question}</h1>
          <span className="rounded bg-gray-100 px-2 py-1 text-sm text-gray-900">Status: {e.status.replace(/_/g, ' ')}</span>
        </div>
        {e.spec && (
          <details className="text-sm">
            <summary className="cursor-pointer text-gray-800">Market specification</summary>
            <pre className="mt-1 overflow-x-auto rounded bg-gray-50 p-2 text-xs">{JSON.stringify(e.spec, null, 2)}</pre>
          </details>
        )}
        <div className="flex flex-wrap items-center gap-3">
          {e.status === 'completed' && <ExportMenu estimateId={id} revision={e.current_revision ?? undefined} />}
          {canEdit && CANCELLABLE.has(e.status) && (
            <button type="button" className="rounded border border-red-700 px-3 py-1 text-sm text-red-800" onClick={() => setConfirmCancel(true)}>Cancel estimate</button>
          )}
        </div>
      </header>

      {CANCELLABLE.has(e.status) && e.status !== 'awaiting_confirmation' && <ProgressTimeline estimateId={id} />}
      {e.status === 'awaiting_confirmation' && <CodeConfirmation estimateId={id} onConfirmed={() => void q.refetch()} />}

      {e.status === 'completed' && (
        <>
          <ResultCards results={results} />
          <RangeChart results={results} />
          <Narrative html={e.narrative?.html} stale={e.narrative?.stale} onRef={onRef} />
          <PublishedComparison comparisons={e.published_comparisons} tam={results.find((r) => r.measure === 'TAM')} onOpenFact={setFactId} />
          <MethodTree estimateId={id} revision={e.current_revision ?? undefined} onOpenFact={setFactId} onOpenAssumption={(a) => focusEl(`assumption-${a}`)} />
          <AssumptionEditor estimateId={id} canEdit={canEdit} />
          {canEdit && <SamSomSettings estimateId={id} currency={results[0]?.currency ?? 'USD'} />}
        </>
      )}
      {(e.status === 'failed' || e.status === 'cancelled') && <p role="status" className="text-gray-800">This estimate is {e.status}.</p>}

      <FactDrawer factId={factId} onClose={() => setFactId(null)} />
      <Dialog.Root open={confirmCancel} onOpenChange={setConfirmCancel}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 bg-black/40" />
          <Dialog.Content className="fixed left-1/2 top-1/2 w-[90vw] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-lg bg-white p-5 shadow-lg">
            <Dialog.Title className="text-lg font-semibold">Cancel this estimate?</Dialog.Title>
            <Dialog.Description className="mt-2 text-sm text-gray-700">Work in progress stops and cannot be resumed.</Dialog.Description>
            <div className="mt-4 flex justify-end gap-2">
              <Dialog.Close className="rounded border px-3 py-1">Keep running</Dialog.Close>
              <button type="button" disabled={cancel.isPending} className="rounded bg-red-700 px-3 py-1 text-white" onClick={() => cancel.mutate()}>Cancel estimate</button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </main>
  )
}
