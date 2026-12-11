import { useMutation, useQueryClient } from '@tanstack/react-query'
import { patchAssumption, type AssumptionPatch } from '../../../api/results'
import type { Assumption } from '../../../api/types'
import { useApplyRevision } from './useEstimate'

export const assumptionsKey = (id: string) => ['assumptions', id] as const

export function useUpdateAssumption(estimateId: string) {
  const qc = useQueryClient()
  const applyRevision = useApplyRevision(estimateId)
  const key = assumptionsKey(estimateId)
  return useMutation({
    mutationFn: ({ assumption, patch }: { assumption: Assumption; patch: AssumptionPatch }) =>
      patchAssumption(estimateId, assumption.id, assumption.version, patch),
    // Optimistic: every view of the list shows the new range at once; a failed save puts the old one back.
    onMutate: async ({ assumption, patch }) => {
      await qc.cancelQueries({ queryKey: key })
      const previous = qc.getQueryData<Assumption[]>(key)
      qc.setQueryData<Assumption[]>(key, (list) =>
        list?.map((a) => (a.id === assumption.id ? { ...a, range: patch.range, rationale: patch.rationale, origin: 'user' } : a)),
      )
      return { previous }
    },
    onError: (_err, _vars, ctx) => {
      if (ctx?.previous) qc.setQueryData(key, ctx.previous)
    },
    onSuccess: async (data) => {
      qc.setQueryData<Assumption[]>(key, (list) => list?.map((a) => (a.id === data.assumption.id ? data.assumption : a)))
      await applyRevision(data)
    },
  })
}
