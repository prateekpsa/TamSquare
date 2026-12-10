import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Dialog } from 'radix-ui'
import { useState } from 'react'
import { toast } from 'sonner'
import { listSources, setSourceEnabled, type Source } from '../../../api/sources'
import { usePermissions } from '../../../auth/usePermissions'
import { formatDate } from '../../../lib/format'
import { TierBadge } from '../../estimates/components/badges'

export default function SourcesPage() {
  const { isAdmin } = usePermissions()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['sources'], queryFn: ({ signal }) => listSources(signal) })
  const [confirm, setConfirm] = useState<Source | null>(null)
  const m = useMutation({
    mutationFn: (s: Source) => setSourceEnabled(s.slug, !s.enabled),
    onSuccess: (_d, s) => { toast.success(`${s.name} ${s.enabled ? 'disabled' : 'enabled'}.`); void qc.invalidateQueries({ queryKey: ['sources'] }) },
    onError: (e: Error) => toast.error(e.message || 'Could not update the source.'),
    onSettled: () => setConfirm(null),
  })
  const toggle = (s: Source) => (s.enabled ? setConfirm(s) : m.mutate(s)) // disabling is destructive: confirm
  return (
    <main className="mx-auto max-w-5xl space-y-4 p-4">
      <h1 className="text-2xl font-semibold">Data sources</h1>
      {q.isPending ? <p role="status">Loading sources…</p> : q.isError ? <p role="alert" className="text-red-800">Could not load sources.</p> : (
        <table className="w-full text-left text-sm">
          <thead><tr className="border-b"><th scope="col" className="py-1">Source</th><th scope="col">Publisher</th><th scope="col">Default tier</th><th scope="col">Health</th><th scope="col">Licence</th><th scope="col">Status</th></tr></thead>
          <tbody>
            {q.data.map((s) => (
              <tr key={s.slug} className="border-b">
                <td className="py-1 font-medium">{s.name}</td>
                <td>{s.publisher}</td>
                <td><TierBadge tier={s.default_tier} /></td>
                <td>{s.health}{s.last_health_check_at ? <span className="block text-xs text-gray-600">checked {formatDate(s.last_health_check_at)}</span> : null}</td>
                <td>{s.licence_name}</td>
                <td>
                  {isAdmin ? (
                    <button type="button" disabled={m.isPending} onClick={() => toggle(s)} className="rounded border px-2 py-1 disabled:opacity-60" aria-label={`${s.enabled ? 'Disable' : 'Enable'} ${s.name}`}>
                      {s.enabled ? 'Enabled · disable' : 'Disabled · enable'}
                    </button>
                  ) : s.enabled ? 'Enabled' : 'Disabled'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <Dialog.Root open={!!confirm} onOpenChange={(o) => !o && setConfirm(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 bg-black/40" />
          <Dialog.Content className="fixed left-1/2 top-1/2 w-[90vw] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-lg bg-white p-5 shadow-lg">
            <Dialog.Title className="text-lg font-semibold">Disable {confirm?.name}?</Dialog.Title>
            <Dialog.Description className="mt-2 text-sm text-gray-700">New estimates will stop fetching from this source. Existing facts are kept.</Dialog.Description>
            <div className="mt-4 flex justify-end gap-2">
              <Dialog.Close className="rounded border px-3 py-1">Keep enabled</Dialog.Close>
              <button type="button" disabled={m.isPending} className="rounded bg-red-700 px-3 py-1 text-white" onClick={() => confirm && m.mutate(confirm)}>Disable</button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </main>
  )
}
