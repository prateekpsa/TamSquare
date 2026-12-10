import { useMutation, useQueryClient } from '@tanstack/react-query'
import { patchAssumption, type AssumptionPatch } from '../../../api/results'
import type { Assumption } from '../../../api/types'
import { useApplyRevision } from './useEstimate'

export const assumptionsKey = (id: string) => ['assumptions', id] as const

export function useUpdateAssumption(estimateId: string) {
  const qc = useQueryClient()
  const applyRevision = useApplyRevision(estimateId)
  return useMutation({
    mutationFn: ({ assumption, patch }: { assumption: Assumption; patch: AssumptionPatch }) =>
      patchAssumption(estimateId, assumption.id, assumption.version, patch),
    onSuccess: (data) => {
      qc.setQueryData<Assumption[]>(assumptionsKey(estimateId), (list) =>
        list?.map((a) => (a.id === data.assumption.id ? data.assumption : a)),
      )
      applyRevision(data)
    },
  })
}
