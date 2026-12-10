import { apiFetch } from './client'

export type AuditEvent = {
  id: number | string
  occurred_at: string
  actor: { id: string; display_name?: string } | null
  actor_id?: string | null
  action: string
  object_type: string
  object_id: string
  request_id: string | null
  data: Record<string, unknown>
}

export type AuditFilters = {
  object_type?: string
  object_id?: string
  action?: string
  actor_id?: string
  cursor?: string
}

export type Page<T> = { results: T[]; next_cursor: string | null; previous_cursor: string | null }

export const listAuditEvents = (filters: AuditFilters, signal?: AbortSignal) => {
  const q = new URLSearchParams({ page_size: '50' })
  for (const [k, v] of Object.entries(filters)) if (v) q.set(k, v)
  return apiFetch<Page<AuditEvent>>(`/audit-events?${q}`, { signal })
}
