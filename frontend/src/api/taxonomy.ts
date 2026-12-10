import { apiFetch } from './client'
import type { TaxonomyCode } from './types'

export function searchCodes(q: string, system?: string, limit = 10, signal?: AbortSignal) {
  const p = new URLSearchParams({ q, limit: String(limit) })
  if (system) p.set('system', system)
  return apiFetch<{ results: TaxonomyCode[] }>(`/taxonomy/codes/search?${p}`, { signal })
}
