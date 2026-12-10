// Shared React Query keys for estimates (also used by the results screens).
export const estimateKeys = {
  all: ['estimates'] as const,
  list: (filters: unknown) => ['estimates', 'list', filters] as const,
  detail: (id: string) => ['estimate', id] as const,
  codeMappings: (id: string) => ['estimate', id, 'code-mappings'] as const,
}
