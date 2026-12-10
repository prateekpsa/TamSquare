import { apiFetch, apiUrl } from './client'
import type { Fact } from './types'

export const getFact = (id: string, signal?: AbortSignal) =>
  apiFetch<Fact>(`/facts/${encodeURIComponent(id)}`, { signal })

/** Navigating here 302s to a short-lived signed URL (analyst, admin). */
export const factSnapshotUrl = (id: string) => apiUrl(`/facts/${encodeURIComponent(id)}/snapshot`)

export type PublishedFigureInput = {
  report: {
    publisher: string
    title: string
    publication_date: string
    url: string
    method_disclosed: boolean
    method_notes: string
  }
  figure: {
    label: string
    value: string
    unit: string
    currency: string | null
    period_label: string
    geography: string
    quote: string
    page_ref: string
  }
}

export const createPublishedFigure = (input: PublishedFigureInput) =>
  apiFetch<Fact>('/published-figures', { method: 'POST', body: input })
