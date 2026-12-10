import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { listAuditEvents, type AuditFilters } from '../../../api/audit'
import { usePermissions } from '../../../auth/usePermissions'
import { formatDate } from '../../../lib/format'

const FILTERS: { k: keyof AuditFilters; label: string }[] = [
  { k: 'object_type', label: 'Object type' },
  { k: 'object_id', label: 'Object ID' },
  { k: 'action', label: 'Action' },
  { k: 'actor_id', label: 'Actor ID' },
]

export default function AuditPage() {
  const { isAdmin } = usePermissions()
  const [draft, setDraft] = useState<AuditFilters>({})
  const [filters, setFilters] = useState<AuditFilters>({})
  const [cursors, setCursors] = useState<string[]>([]) // stack of cursors for back navigation
  const cursor = cursors.at(-1)
  const q = useQuery({
    queryKey: ['audit', filters, cursor],
    queryFn: ({ signal }) => listAuditEvents({ ...filters, cursor }, signal),
    enabled: isAdmin,
    placeholderData: keepPreviousData,
  })
  if (!isAdmin) return <main className="p-4"><p role="alert">Only administrators can read the audit log.</p></main>
  const apply = (e: FormEvent) => { e.preventDefault(); setFilters(draft); setCursors([]) }
  return (
    <main className="mx-auto max-w-6xl space-y-4 p-4">
      <h1 className="text-2xl font-semibold">Audit log</h1>
      <form onSubmit={apply} className="flex flex-wrap items-end gap-2" aria-label="Filter audit events">
        {FILTERS.map(({ k, label }) => (
          <div key={k}>
            <label htmlFor={`audit-${k}`} className="block text-xs font-medium">{label}</label>
            <input id={`audit-${k}`} className="rounded border px-2 py-1" value={draft[k] ?? ''} onChange={(e) => setDraft({ ...draft, [k]: e.target.value.trim() })} />
          </div>
        ))}
        <button type="submit" className="rounded bg-blue-700 px-3 py-1 text-white">Apply</button>
      </form>
      {q.isPending ? <p role="status">Loading…</p> : q.isError ? <p role="alert" className="text-red-800">Could not load audit events.</p> : !q.data.results.length ? <p>No events match.</p> : (
        <table className="w-full text-left text-sm">
          <thead><tr className="border-b"><th scope="col" className="py-1">When</th><th scope="col">Actor</th><th scope="col">Action</th><th scope="col">Object</th><th scope="col">Changes</th></tr></thead>
          <tbody>
            {q.data.results.map((ev) => (
              <tr key={ev.id} className="border-b align-top">
                <td className="py-1 whitespace-nowrap">{formatDate(ev.occurred_at)}</td>
                <td>{ev.actor?.display_name ?? ev.actor?.id ?? ev.actor_id ?? 'system'}</td>
                <td>{ev.action}</td>
                <td>{ev.object_type} <code className="text-xs">{ev.object_id}</code></td>
                <td><pre className="max-w-md overflow-x-auto whitespace-pre-wrap text-xs">{Object.keys(ev.data ?? {}).length ? JSON.stringify(ev.data, null, 1) : ''}</pre></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <nav aria-label="Pagination" className="flex gap-2">
        <button type="button" className="rounded border px-3 py-1 disabled:opacity-50" disabled={!cursors.length} onClick={() => setCursors(cursors.slice(0, -1))}>Previous</button>
        <button type="button" className="rounded border px-3 py-1 disabled:opacity-50" disabled={!q.data?.next_cursor} onClick={() => q.data?.next_cursor && setCursors([...cursors, q.data.next_cursor])}>Next</button>
      </nav>
    </main>
  )
}
