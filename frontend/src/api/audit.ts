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

/** Action names the backend writes (backend/apps/*, via record_event); used as filter suggestions only. */
export const KNOWN_AUDIT_ACTIONS = [
  'assumption.updated',
  'audit.pruned',
  'auth.login',
  'auth.login_failed',
  'auth.logout',
  'auth.refresh_reuse_detected',
  'estimate.cancelled',
  'estimate.codes_confirmed',
  'estimate.created',
  'estimate.sam_segments_updated',
  'estimate.som_settings_updated',
  'export.created',
  'export.downloaded',
  'published_figure.added',
  'snapshot.downloaded',
  'source.disabled',
  'source.enabled',
  'user.activated',
  'user.created',
  'user.deactivated',
  'user.role_changed',
  'user.updated',
] as const

/** Object types the backend writes; used as filter suggestions only. */
export const KNOWN_AUDIT_OBJECT_TYPES = [
  'assumption',
  'audit_event',
  'data_source',
  'estimate',
  'export_file',
  'fact',
  'raw_snapshot',
  'user',
] as const
