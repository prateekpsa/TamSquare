import { useMutation, useQueries } from '@tanstack/react-query'
import { ChevronDown, Download, FileJson, FileSpreadsheet, FileText, RefreshCw, X } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { ApiError } from '../../../api/client'
import { createExport, getExport, type ExportFormat, type ExportJob } from '../../../api/exports'
import {
  Badge,
  Button,
  buttonClass,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  IconButton,
  Popover,
  PopoverContent,
  PopoverTrigger,
  type BadgeTone,
} from '../../../components/ui'

const FORMATS: ExportFormat[] = ['xlsx', 'pdf', 'prov_json']
const LABELS: Record<ExportFormat, string> = { xlsx: 'Excel workbook', pdf: 'PDF report', prov_json: 'Provenance JSON' }
const ICONS: Record<ExportFormat, ReactNode> = { xlsx: <FileSpreadsheet aria-hidden />, pdf: <FileText aria-hidden />, prov_json: <FileJson aria-hidden /> }
const TONE: Record<ExportJob['status'], BadgeTone> = { queued: 'neutral', running: 'info', ready: 'success', failed: 'danger', expired: 'warning' }
const STATUS_TEXT: Record<ExportJob['status'], string> = {
  queued: 'Preparing',
  running: 'Preparing',
  ready: 'Ready',
  failed: 'Failed',
  expired: 'Link expired',
}

const ACTIVE = new Set<ExportJob['status']>(['queued', 'running'])
const isActive = (s: ExportJob['status']) => ACTIVE.has(s)

type FormatJob = ExportJob & { format: ExportFormat }

/** Poll each job until it settles. Same query key as the rows, so the cache is shared. */
const exportQuery = (job: FormatJob) => ({
  queryKey: ['export', job.id] as const,
  queryFn: ({ signal }: { signal: AbortSignal }) => getExport(job.id, signal),
  initialData: job,
  refetchInterval: (s: { state: { data?: ExportJob } }) => (isActive(s.state.data?.status ?? 'queued') ? 2000 : false),
})

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

function ExportRow({ job, onRetry, onDismiss }: { job: FormatJob; onRetry: () => void; onDismiss: () => void }) {
  const label = LABELS[job.format]
  const settled = !isActive(job.status)
  return (
    <li className="flex flex-wrap items-center gap-x-2 gap-y-1 py-2 text-sm first:pt-0 last:pb-0">
      <span className="font-medium text-fg">{label}</span>
      <Badge tone={TONE[job.status] ?? 'neutral'}>{STATUS_TEXT[job.status] ?? job.status}</Badge>
      {/* Decorative: progress is announced once, by the live region. */}
      {!settled && <span aria-hidden className="size-4 animate-spin rounded-full border-2 border-current border-t-transparent text-fg-subtle" />}
      <span className="ml-auto flex items-center gap-1">
        {job.status === 'ready' && job.download_url && (
          <a href={job.download_url} className={buttonClass({ variant: 'secondary', size: 'sm' })} rel="noopener noreferrer">
            <Download aria-hidden />
            Download <span className="sr-only">{label} </span>
            {job.byte_size ? <span className="font-normal text-fg-muted">({formatBytes(job.byte_size)})</span> : null}
          </a>
        )}
        {(job.status === 'failed' || job.status === 'expired') && (
          <Button variant="secondary" size="sm" onClick={onRetry}>
            <RefreshCw aria-hidden />
            Try again <span className="sr-only">{label}</span>
          </Button>
        )}
        {settled && <IconButton size="sm" label={`Dismiss ${label}`} icon={<X />} onClick={onDismiss} />}
      </span>
    </li>
  )
}

export default function ExportMenu({ estimateId, revision }: { estimateId: string; revision?: number }) {
  // One job per format: starting the same format again replaces its row.
  const [jobs, setJobs] = useState<Partial<Record<ExportFormat, FormatJob>>>({})
  const [panelOpen, setPanelOpen] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [showPanel, setShowPanel] = useState(false)
  const [pdfUnavailable, setPdfUnavailable] = useState(false)
  // Focus goes to the panel when a job starts; the menu must not pull it back to its button on the way out.
  const starting = useRef(false)
  const exportButton = useRef<HTMLButtonElement>(null)
  const [announcement, setAnnouncement] = useState('')
  // What was last announced, per job, so a change is said once (adjusted during render, see below).
  const [said, setSaid] = useState<{ snapshot: string; status: Record<string, ExportJob['status']> }>({ snapshot: '', status: {} })
  // Failures already shown as a toast. Only the effect below touches it.
  const [toasted] = useState(() => new Set<string>())
  const list = FORMATS.flatMap((f) => jobs[f] ?? [])
  const live = useQueries({ queries: list.map(exportQuery) })
  // Current state of every job (the state holds the first response; the queries hold the polled one).
  const current: FormatJob[] = list.map((j, i) => ({ ...j, ...(live[i]?.data ?? {}), format: j.format }))
  const busy = (f: ExportFormat) => current.some((j) => j.format === f && isActive(j.status))
  const active = current.some((j) => isActive(j.status))
  const readyCount = current.filter((j) => j.status === 'ready').length

  // Say what changed once per change; the badges in the panel are not live regions.
  const snapshot = current.map((j) => `${j.format}|${j.id}|${j.status}`).join(',')
  const entries = snapshot ? snapshot.split(',').map((e) => e.split('|') as [ExportFormat, string, ExportJob['status']]) : []
  if (said.snapshot !== snapshot) {
    const status = { ...said.status }
    const messages: string[] = []
    for (const [format, id, now] of entries) {
      const before = status[`${format}|${id}`]
      status[`${format}|${id}`] = now
      if (before === now) continue
      if (now === 'ready') messages.push(`${LABELS[format]} is ready to download.`)
      else if (now === 'expired') messages.push(`The ${LABELS[format]} link expired. Export it again.`)
      else if (before === undefined && isActive(now)) messages.push(`Preparing ${LABELS[format]}.`)
    }
    setSaid({ snapshot, status })
    if (messages.length) setAnnouncement(messages.join(' '))
  }
  // A failure is a toast rather than a line in the live region: it is the one outcome that needs the person to act.
  useEffect(() => {
    for (const entry of snapshot ? snapshot.split(',') : []) {
      const [format, id, status] = entry.split('|') as [ExportFormat, string, ExportJob['status']]
      if (status !== 'failed' || toasted.has(`${format}|${id}`)) continue
      toasted.add(`${format}|${id}`)
      toast.error(`${LABELS[format]} could not be prepared. Try again.`)
    }
  }, [snapshot, toasted])

  // A started export opens the panel, but only once the menu has closed and handed focus back.
  if (showPanel && !menuOpen) {
    setShowPanel(false)
    setPanelOpen(true)
  }

  const m = useMutation({
    mutationFn: (format: ExportFormat) => createExport(estimateId, format, revision),
    onSuccess: (job, format) => {
      setJobs((j) => ({ ...j, [format]: { ...job, format } }))
      setShowPanel(true)
    },
    onError: (e: Error, format) => {
      starting.current = false
      exportButton.current?.focus()
      const status = e instanceof ApiError ? e.status : (e as { status?: number }).status
      if (status === 503 && format === 'pdf') {
        setPdfUnavailable(true) // shown beside the menu item, not as a toast
        return
      }
      toast.error(status === 409 ? 'There are no results to export yet.' : e.message || 'Could not start the export.')
    },
  })
  const changePanel = (open: boolean) => {
    setPanelOpen(open)
    if (!open) starting.current = false
  }
  const start = (f: ExportFormat) => {
    starting.current = true
    m.mutate(f)
  }
  const dismiss = (f: ExportFormat) =>
    setJobs((j) => {
      const { [f]: _gone, ...rest } = j
      return rest
    })

  return (
    <div className="flex items-center gap-2">
      <DropdownMenu open={menuOpen} onOpenChange={setMenuOpen}>
        <DropdownMenuTrigger asChild>
          <Button ref={exportButton} variant="secondary" loading={m.isPending}>
            {!m.isPending && <Download aria-hidden />}
            Export
            <ChevronDown aria-hidden />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent
          onCloseAutoFocus={(e) => {
            if (starting.current || panelOpen) e.preventDefault()
          }}
        >
          {FORMATS.map((f) => (
            <DropdownMenuItem key={f} disabled={(f === 'pdf' && pdfUnavailable) || busy(f)} onSelect={() => start(f)}>
              {ICONS[f]}
              {LABELS[f]}
              {f === 'pdf' && pdfUnavailable ? (
                <span className="ml-auto text-xs text-fg-muted">Not available yet</span>
              ) : (
                busy(f) && <span className="ml-auto text-xs text-fg-muted">Preparing…</span>
              )}
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
      {current.length > 0 && (
        <Popover open={panelOpen} onOpenChange={changePanel}>
          <PopoverTrigger asChild>
            <Button variant="ghost" aria-label={active ? 'Downloads (preparing)' : readyCount > 0 ? `Downloads, ${readyCount} ready` : 'Downloads'}>
              {active ? <span aria-hidden className="size-4 animate-spin rounded-full border-2 border-current border-t-transparent" /> : null}
              Downloads
              {readyCount > 0 && !active && <Badge tone="success">{readyCount}</Badge>}
            </Button>
          </PopoverTrigger>
          <PopoverContent align="end" className="w-96">
            <ul aria-label="Export jobs" className="divide-y divide-border">
              {current.map((j) => (
                <ExportRow key={j.format} job={j} onRetry={() => start(j.format)} onDismiss={() => dismiss(j.format)} />
              ))}
            </ul>
          </PopoverContent>
        </Popover>
      )}
      {pdfUnavailable && <span className="text-xs text-fg-muted">PDF export isn't available yet.</span>}
      <p role="status" className="sr-only">
        {announcement}
      </p>
    </div>
  )
}
