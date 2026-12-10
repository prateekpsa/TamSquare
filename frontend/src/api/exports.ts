import { apiFetch } from './client'

// All export paths live here (api_contracts.md §7).
export type ExportFormat = 'xlsx' | 'pdf' | 'prov_json'
export type ExportJob = {
  id: string
  status: 'queued' | 'running' | 'ready' | 'failed' | 'expired'
  estimate_id?: string
  revision?: number
  format?: ExportFormat
  byte_size?: number | null
  // Relative /api/v1/exports/download/<token>, valid 5 minutes; null unless ready.
  download_url?: string | null
  expires_at?: string | null
  created_at?: string
}

export const createExport = (estimateId: string, format: ExportFormat, revision?: number) =>
  apiFetch<ExportJob>(`/estimates/${encodeURIComponent(estimateId)}/exports`, {
    method: 'POST',
    body: revision != null ? { format, revision } : { format },
    headers: { 'Idempotency-Key': crypto.randomUUID() },
  })

export const getExport = (exportId: string, signal?: AbortSignal) =>
  apiFetch<ExportJob>(`/exports/${encodeURIComponent(exportId)}`, { signal })
