import { apiFetch } from './client'
import type { Assumption, CalcNode, Estimate, EstimateResult, MethodTree, Range, SamSegment } from './types'

export type RevisionResults = { revision: number; results: EstimateResult[] }
export type AssumptionUpdate = RevisionResults & { assumption: Assumption }
export type AssumptionPatch = { range: Range; rationale: string }
export type { SamSegment }
/** Body of one SAM segment. Without `share` the server keeps any share the segment already has. */
export type SamSegmentInput = SamSegment & { share?: Range; rationale?: string }
export type SomSettings = {
  horizon_years: number
  share: Range
  conversion_rate: Range
  revenue_per_customer: Range & { currency: string }
}

const base = (id: string) => `/estimates/${encodeURIComponent(id)}`

export const getEstimate = (id: string, signal?: AbortSignal) =>
  apiFetch<Estimate>(base(id), { signal })

export const cancelEstimate = (id: string) =>
  apiFetch<unknown>(`${base(id)}/cancel`, { method: 'POST' })

export const getMethodTree = (id: string, revision?: number, signal?: AbortSignal) =>
  apiFetch<MethodTree>(
    `${base(id)}/method-tree${revision != null ? `?revision=${revision}` : ''}`,
    { signal },
  )

export const getCalcNode = (id: string, nodeId: string, signal?: AbortSignal) =>
  apiFetch<CalcNode>(`${base(id)}/calc-nodes/${encodeURIComponent(nodeId)}`, { signal })

export const getAssumptions = async (id: string, signal?: AbortSignal) => {
  const data = await apiFetch<Assumption[] | { results: Assumption[] }>(
    `${base(id)}/assumptions`,
    { signal },
  )
  return Array.isArray(data) ? data : data.results
}

export const patchAssumption = (
  id: string,
  assumptionId: string,
  version: number,
  body: AssumptionPatch,
) =>
  apiFetch<AssumptionUpdate>(`${base(id)}/assumptions/${encodeURIComponent(assumptionId)}`, {
    method: 'PATCH',
    body,
    ifMatch: String(version),
  })

export const putSamSegments = (id: string, segments: SamSegmentInput[]) =>
  apiFetch<RevisionResults>(`${base(id)}/sam-segments`, { method: 'PUT', body: { segments } })

export const putSomSettings = (id: string, settings: SomSettings) =>
  apiFetch<RevisionResults>(`${base(id)}/som-settings`, { method: 'PUT', body: settings })
