import { useMutation, useQueries } from '@tanstack/react-query'
import { ChevronDown, Download, FileJson, FileSpreadsheet, FileText, RefreshCw } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { ApiError } from '../../../api/client'
import { createExport, getExport, type ExportFormat, type ExportJob } from '../../../api/exports'
import {
  Badge,
  Button,
  buttonClass,
  Callout,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  Spinner,
  type BadgeTone,
} from '../../../components/ui'

const LABELS: Record<ExportFormat, string> = { xlsx: 'Excel workbook', pdf: 'PDF report', prov_json: 'Provenance JSON' }
const ICONS: Record<ExportFormat, ReactNode> = { xlsx: <FileSpreadsheet aria-hidden />, pdf: <FileText aria-hidden />, prov_json: <FileJson aria-hidden /> }
const TONE: Record<ExportJob['status'], BadgeTone> = { queued: 'neutral', running: 'info', ready: 'success', failed: 'danger', expired: 'warning' }
const STATUS_TEXT: Record<ExportJob['status'], string> = { queued: 'queued', running: 'running', ready: 'ready', failed: 'failed', expired: 'link expired, export again' }

const ACTIVE = new Set<ExportJob['status']>(['queued', 'running'])

/** Poll each job until it settles. Same query key as the rows, so the cache is shared. */
const exportQuery = (job: ExportJob & { format: ExportFormat }) => ({
  queryKey: ['export', job.id] as const,
  queryFn: ({ signal }: { signal: AbortSignal }) => getExport(job.id, signal),
  initialData: job,
  refetchInterval: (s: { state: { data?: ExportJob } }) => (ACTIVE.has(s.state.data?.status ?? 'queued') ? 2000 : false),
})

function ExportRow({ format, job, onRetry }: { format: ExportFormat; job: ExportJob; onRetry: () => void }) {
  const polling = ACTIVE.has(job.status)
  const label = LABELS[format]
  return (
    <li className="flex flex-wrap items-center gap-2 text-sm">
      <span className="font-medium text-fg">{label}</span>
      <Badge tone={TONE[job.status] ?? 'neutral'}>{STATUS_TEXT[job.status] ?? job.status}</Badge>
      {polling && <Spinner label={`Preparing ${label}…`} />}
      {job.status === 'ready' && job.download_url && (
        <a href={job.download_url} className={buttonClass({ variant: 'secondary', size: 'sm' })} rel="noopener noreferrer">
          <Download aria-hidden />
          Download<span className="sr-only"> {label}</span>
          {job.byte_size ? <span className="font-normal text-fg-muted">({formatBytes(job.byte_size)})</span> : null}
        </a>
      )}
      {(job.status === 'failed' || job.status === 'expired') && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          <RefreshCw aria-hidden />
          Try again<span className="sr-only"> {label}</span>
        </Button>
      )}
    </li>
  )
}

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

export default function ExportMenu({ estimateId, revision }: { estimateId: string; revision?: number }) {
  const [jobs, setJobs] = useState<(ExportJob & { format: ExportFormat })[]>([])
  const [pdfUnavailable, setPdfUnavailable] = useState(false)
  const live = useQueries({ queries: jobs.map(exportQuery) })
  // Current state of every job (the list holds the first response; the queries hold the polled one).
  const current = jobs.map((j, i) => ({ ...j, ...(live[i]?.data ?? {}), format: j.format }))
  const busy = (f: ExportFormat) => current.some((j) => j.format === f && ACTIVE.has(j.status))
  // Tell the user once when a job fails; the row itself offers a retry.
  const told = useRef(new Set<string>())
  useEffect(() => {
    for (const j of current)
      if (j.status === 'failed' && !told.current.has(j.id)) {
        told.current.add(j.id)
        toast.error(`${LABELS[j.format]} could not be prepared. Try again.`)
      }
  })
  const m = useMutation({
    mutationFn: (format: ExportFormat) => createExport(estimateId, format, revision),
    onSuccess: (job, format) => setJobs((j) => [{ ...job, format }, ...j]),
    onError: (e: Error, format) => {
      const status = e instanceof ApiError ? e.status : (e as { status?: number }).status
      if (status === 503 && format === 'pdf') {
        setPdfUnavailable(true) // shown as a Callout, not a toast
        return
      }
      toast.error(status === 409 ? 'There are no results to export yet.' : e.message || 'Could not start the export.')
    },
  })
  return (
    <div className="flex flex-col items-start gap-2">
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="secondary" loading={m.isPending}>
            {!m.isPending && <Download aria-hidden />}
            Export
            <ChevronDown aria-hidden />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent>
          {(Object.keys(LABELS) as ExportFormat[]).map((f) => (
            <DropdownMenuItem key={f} disabled={(f === 'pdf' && pdfUnavailable) || busy(f)} onSelect={() => m.mutate(f)}>
              {ICONS[f]}
              {LABELS[f]}
              {busy(f) && <span className="ml-auto text-xs text-fg-muted">Preparing…</span>}
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
      {pdfUnavailable && (
        <Callout tone="info" role="status" className="max-w-sm">
          PDF export isn't available yet.
        </Callout>
      )}
      {current.length > 0 && (
        <ul aria-live="polite" aria-label="Export jobs" className="space-y-1">
          {current.map((j) => (
            <ExportRow key={j.id} format={j.format} job={j} onRetry={() => m.mutate(j.format)} />
          ))}
        </ul>
      )}
    </div>
  )
}
