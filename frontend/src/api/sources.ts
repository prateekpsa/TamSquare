import { apiFetch } from './client'

export type Source = {
  slug: string
  name: string
  publisher: string
  default_tier: string
  enabled: boolean
  health: string
  last_health_check_at: string | null
  licence_name: string
}

export const listSources = (signal?: AbortSignal) =>
  apiFetch<{ results: Source[] }>('/sources', { signal }).then((d) => d.results)

export const setSourceEnabled = (slug: string, enabled: boolean) =>
  apiFetch<Source>(`/sources/${encodeURIComponent(slug)}`, { method: 'PATCH', body: { enabled } })
