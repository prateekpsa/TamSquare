import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useState } from 'react'
import { getEstimate, type RevisionResults } from '../../../api/results'
import type { Estimate } from '../../../api/types'

const ACTIVE = new Set(['queued', 'parsing', 'awaiting_confirmation', 'running'])

export const estimateKey = (id: string) => ['estimate', id] as const

/** How long to keep polling for a regenerated narrative before giving up (F7). */
export const NARRATIVE_POLL_LIMIT_MS = 2 * 60_000
const POLL_MS = 4000

export function useEstimate(id: string) {
  // The revision whose regeneration we stopped waiting for. Keyed by revision so a new edit
  // (which makes the narrative stale again) starts a fresh wait.
  const [gaveUpRevision, setGaveUpRevision] = useState<number | null>(null)
  const query = useQuery({
    queryKey: estimateKey(id),
    queryFn: ({ signal }) => getEstimate(id, signal),
    enabled: !!id,
    // ProgressTimeline streams steps; poll lightly so status / stale narrative flip.
    refetchInterval: (q) => {
      const e = q.state.data
      if (!e) return false
      if (ACTIVE.has(e.status)) return POLL_MS
      return e.narrative?.stale && gaveUpRevision !== e.current_revision ? POLL_MS : false
    },
  })

  const stale = !!query.data?.narrative?.stale
  const revision = query.data?.current_revision ?? null
  useEffect(() => {
    if (!stale) return
    const timer = setTimeout(() => setGaveUpRevision(revision), NARRATIVE_POLL_LIMIT_MS)
    return () => clearTimeout(timer)
  }, [stale, revision])

  /** True once a stale narrative has not been regenerated within the polling limit. */
  const narrativeGaveUp = stale && gaveUpRevision === revision
  return { ...query, narrativeGaveUp }
}

/**
 * Apply a new revision's results to the cached estimate without refetching.
 * Any refetch already in flight (e.g. the poll while the narrative is stale) is cancelled first:
 * otherwise its older response could land afterwards and roll the cache back to the previous
 * revision (F3).
 */
export function useApplyRevision(id: string) {
  const qc = useQueryClient()
  return useCallback(
    async ({ revision, results }: RevisionResults) => {
      await qc.cancelQueries({ queryKey: estimateKey(id) })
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
