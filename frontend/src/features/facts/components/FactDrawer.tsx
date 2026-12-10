import { useQuery } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { Dialog } from 'radix-ui'
import type { ReactNode } from 'react'
import { factSnapshotUrl, getFact } from '../../../api/facts'
import { usePermissions } from '../../../auth/usePermissions'
import { formatDate } from '../../../lib/format'
import { TierBadge } from '../../estimates/components/badges'
import { tierExplanation } from '../../estimates/components/tiers'

const Row = ({ label, children }: { label: string; children: ReactNode }) =>
  children ? (
    <div className="py-1">
      <dt className="text-xs font-medium uppercase text-gray-600">{label}</dt>
      <dd className="text-sm text-gray-900">{children}</dd>
    </div>
  ) : null

export default function FactDrawer({ factId, onClose }: { factId: string | null; onClose: () => void }) {
  const { isAdmin, roles } = usePermissions()
  const canSnapshot = isAdmin || roles.includes('analyst')
  const q = useQuery({
    queryKey: ['fact', factId],
    queryFn: ({ signal }) => getFact(factId!, signal),
    enabled: !!factId,
  })
  const f = q.data
  return (
    <Dialog.Root open={!!factId} onOpenChange={(o) => !o && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 bg-black/30" />
        <Dialog.Content className="fixed inset-y-0 right-0 w-full max-w-md overflow-y-auto bg-white p-5 shadow-xl">
          <div className="flex items-start justify-between gap-2">
            <Dialog.Title className="text-lg font-semibold">{f?.label ?? 'Source details'}</Dialog.Title>
            <Dialog.Close aria-label="Close" className="rounded p-1 hover:bg-gray-100"><X aria-hidden className="h-5 w-5" /></Dialog.Close>
          </div>
          <Dialog.Description className="sr-only">Provenance of this figure</Dialog.Description>
          {q.isPending ? (
            <p role="status" className="mt-4">Loading…</p>
          ) : q.isError || !f ? (
            <p role="alert" className="mt-4 text-red-800">Could not load this source.</p>
          ) : (
            <dl className="mt-3 divide-y">
              <Row label="Value">{f.value}{f.unit ? ` ${f.currency ?? f.unit}` : ''}</Row>
              <Row label="Reliability">
                <span className="flex items-center gap-2"><TierBadge tier={f.tier} /><span>{tierExplanation(f.tier)}</span></span>
              </Row>
              <Row label="Source">{f.source?.name}</Row>
              <Row label="Publisher">{f.source?.publisher}</Row>
              <Row label="Licence">{f.source?.licence_name}</Row>
              <Row label="Attribution">{f.source?.attribution_text}</Row>
              <Row label="Dataset">{f.dataset?.title}{f.series_id ? ` (series ${f.series_id})` : ''}</Row>
              <Row label="Period">{f.period?.label}</Row>
              <Row label="Geography">{f.geography}</Row>
              <Row label="Industry">{f.industry_code ? `${f.industry_code.code} ${f.industry_code.title}` : null}</Row>
              <Row label="Extraction">
                {f.extraction ? (
                  <>
                    <span>{f.extraction.method.replace(/_/g, ' ')}</span>
                    {f.extraction.path && <code className="ml-2 text-xs">{f.extraction.path}</code>}
                    {f.extraction.page_ref && <span className="ml-2">{f.extraction.page_ref}</span>}
                    {f.extraction.quote && <blockquote className="mt-1 border-l-2 pl-2 italic">“{f.extraction.quote}”</blockquote>}
                  </>
                ) : null}
              </Row>
              <Row label="Released">{f.release_date ? formatDate(f.release_date) : null}</Row>
              <Row label="Retrieved">{f.retrieved_at ? formatDate(f.retrieved_at) : null}</Row>
              <Row label="Link">
                {f.source_url && /^https?:\/\//i.test(f.source_url) ? (
                  <a href={f.source_url} target="_blank" rel="noopener noreferrer" className="break-all text-blue-800 underline">{f.source_url}</a>
                ) : null}
              </Row>
              {canSnapshot && f.snapshot && (
                <Row label="Raw snapshot">
                  <a href={factSnapshotUrl(f.id)} className="text-blue-800 underline">Download snapshot</a>
                  <span className="ml-2 break-all text-xs text-gray-600">SHA-256 {f.snapshot.content_sha256}</span>
                </Row>
              )}
            </dl>
          )}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
