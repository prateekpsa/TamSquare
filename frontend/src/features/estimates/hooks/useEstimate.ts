import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback } from 'react'
import { getEstimate, type RevisionResults } from '../../../api/results'
import type { Estimate } from '../../../api/types'

const ACTIVE = new Set(['queued', 'parsing', 'awaiting_confirmation', 'running'])

export const estimateKey = (id: string) => ['estimate', id] as const

export function useEstimate(id: string) {
  return useQuery({
    queryKey: estimateKey(id),
    queryFn: ({ signal }) => getEstimate(id, signal),
    enabled: !!id,
    // ProgressTimeline streams steps; poll lightly so status / stale narrative flip.
    refetchInterval: (q) => {
      const e = q.state.data
      if (!e) return false
      return ACTIVE.has(e.status) || e.narrative?.stale ? 4000 : false
    },
  })
}

/** Apply a new revision's results to the cached estimate without refetching. */
export function useApplyRevision(id: string) {
  const qc = useQueryClient()
  return useCallback(
    ({ revision, results }: RevisionResults) => {
      qc.setQueryData<Estimate>(estimateKey(id), (old) =>
        old
          ? {
              ...old,
              current_revision: revision,
              results,
              narrative: old.narrative ? { ...old.narrative, stale: true } : old.narrative,
            }
          : old,
      )
      void qc.invalidateQueries({ queryKey: ['method-tree', id] })
    },
    [qc, id],
  )
}
