import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from 'sonner'
import { createExport, getExport, type ExportFormat, type ExportJob } from '../../../api/exports'

const LABELS: Record<ExportFormat, string> = { xlsx: 'Excel workbook', pdf: 'PDF report', prov_json: 'Provenance JSON' }

function ExportStatus({ job }: { job: ExportJob & { format: ExportFormat } }) {
  const q = useQuery({
    queryKey: ['export', job.id],
    queryFn: ({ signal }) => getExport(job.id, signal),
    initialData: job,
    refetchInterval: (s) => (['ready', 'failed', 'expired'].includes(s.state.data?.status ?? '') ? false : 2000),
  })
  const d = q.data
  return (
    <li className="text-sm">
      {LABELS[job.format]}:{' '}
      {d.status === 'ready' && d.download_url ? (
        <a href={d.download_url} className="text-blue-800 underline" rel="noopener noreferrer">Download</a>
      ) : d.status === 'failed' || d.status === 'expired' ? (
        <span className="text-red-800">{d.status === 'failed' ? 'failed' : 'link expired, export again'}</span>
      ) : (
        <span role="status">{d.status}…</span>
      )}
    </li>
  )
}

export default function ExportMenu({ estimateId, revision }: { estimateId: string; revision?: number }) {
  const [jobs, setJobs] = useState<(ExportJob & { format: ExportFormat })[]>([])
  const m = useMutation({
    mutationFn: (format: ExportFormat) => createExport(estimateId, format, revision),
    onSuccess: (job, format) => setJobs((j) => [{ ...job, format }, ...j]),
    onError: (e: Error, format) => {
      const status = (e as { status?: number }).status
      toast.error(
        status === 503 && format === 'pdf'
          ? 'PDF export is not available on this server. Try Excel or provenance JSON.'
          : status === 409
            ? 'There are no results to export yet.'
            : e.message || 'Could not start the export.',
      )
    },
  })
  return (
    <div className="space-y-1">
      <div role="group" aria-label="Export" className="flex flex-wrap gap-2">
        {(Object.keys(LABELS) as ExportFormat[]).map((f) => (
          <button key={f} type="button" disabled={m.isPending} onClick={() => m.mutate(f)} className="rounded border px-2 py-1 text-sm disabled:opacity-60">
            Export {LABELS[f]}
          </button>
        ))}
      </div>
      {jobs.length > 0 && <ul aria-live="polite">{jobs.map((j) => <ExportStatus key={j.id} job={j} />)}</ul>}
    </div>
  )
}
