import { apiFetch } from './client'
import type {
  CodeMapping,
  Confidentiality,
  Estimate,
  EstimateCreated,
  EstimateListItem,
  EstimateStatus,
  ListEnvelope,
} from './types'

export interface EstimateFilters {
  status?: EstimateStatus | ''
  mine?: boolean
  q?: string
}

export function listEstimates(f: EstimateFilters, cursor?: string | null) {
  const p = new URLSearchParams()
  if (f.status) p.set('status', f.status)
  if (f.mine) p.set('mine', 'true')
  if (f.q?.trim()) p.set('q', f.q.trim())
  if (cursor) p.set('cursor', cursor)
  const qs = p.toString()
  return apiFetch<ListEnvelope<EstimateListItem>>(`/estimates${qs ? `?${qs}` : ''}`)
}

export const getEstimate = (id: string, signal?: AbortSignal) =>
  apiFetch<Estimate>(`/estimates/${id}`, { signal })

export const createEstimate = (
  body: { question: string; confidentiality: Confidentiality },
  idempotencyKey: string,
) =>
  apiFetch<EstimateCreated>('/estimates', {
    method: 'POST',
    body,
    headers: { 'Idempotency-Key': idempotencyKey },
  })

export const cancelEstimate = (id: string) =>
  apiFetch<unknown>(`/estimates/${id}/cancel`, { method: 'POST' })

export const getCodeMappings = (id: string) =>
  apiFetch<{ results: CodeMapping[] }>(`/estimates/${id}/code-mappings`)

export interface ConfirmMapping {
  geography: string
  system: string
  code: string
  is_niche: boolean
}

export const confirmCodeMappings = (
  id: string,
  mappings: ConfirmMapping[],
  spec_overrides?: Record<string, unknown>,
) =>
  apiFetch<unknown>(`/estimates/${id}/code-mappings/confirm`, {
    method: 'POST',
    body: spec_overrides ? { mappings, spec_overrides } : { mappings },
  })
