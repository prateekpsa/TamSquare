import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Search, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { toast } from 'sonner'
import { ApiError, errorMessage } from '../../../api/client'
import { confirmCodeMappings, getCodeMappings, type ConfirmMapping } from '../../../api/estimates'
import { searchCodes } from '../../../api/taxonomy'
import { Badge } from '../../../components/ui/Badge'
import { Button } from '../../../components/ui/Button'
import { Card } from '../../../components/ui/Card'
import { EmptyState } from '../../../components/ui/EmptyState'
import { ErrorState } from '../../../components/ui/ErrorState'
import { Spinner } from '../../../components/ui/Spinner'
import { formatPercent } from '../../../lib/decimal'
import { estimateKeys } from '../queryKeys'

type Row = ConfirmMapping & { title: string; confidence?: string }
const key = (r: { geography: string; system: string; code: string }) => `${r.geography}|${r.system}|${r.code}`

export function CodeConfirmation({ estimateId, onConfirmed }: { estimateId: string; onConfirmed(): void }) {
  const qc = useQueryClient()
  const mappings = useQuery({
    queryKey: estimateKeys.codeMappings(estimateId),
    queryFn: () => getCodeMappings(estimateId),
  })
  const [rows, setRows] = useState<Row[] | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Local edits start from the proposals; later refetches do not overwrite them.
  const proposed = useMemo<Row[]>(
    () =>
      (mappings.data?.results ?? []).map((m) => ({
        geography: m.geography,
        system: m.system,
        code: m.code,
        title: m.title,
        is_niche: m.is_niche,
        confidence: m.confidence,
      })),
    [mappings.data],
  )

  // Geography → classification system, learned from the proposals (e.g. US → naics_2022).
  const systems = useMemo(() => {
    const m = new Map<string, string>()
    for (const r of mappings.data?.results ?? []) if (!m.has(r.geography)) m.set(r.geography, r.system)
    return m
  }, [mappings.data])

  if (mappings.isPending) return <Spinner label="Loading proposed codes…" />
  if (mappings.isError)
    return <ErrorState title="Could not load proposed codes" error={mappings.error} onRetry={() => mappings.refetch()} />

  const list = rows ?? proposed
  const update = (k: string, patch: Partial<Row>) =>
    setRows(list.map((r) => (key(r) === k ? { ...r, ...patch } : r)))
  const remove = (k: string) => setRows(list.filter((r) => key(r) !== k))
  const add = (r: Row) => !list.some((x) => key(x) === key(r)) && setRows([...list, r])

  const confirm = async () => {
    if (submitting) return
    setSubmitting(true)
    setError(null)
    try {
      await confirmCodeMappings(
        estimateId,
        list.map(({ geography, system, code, is_niche }) => ({ geography, system, code, is_niche })),
      )
      toast.success('Codes confirmed. Calculating…')
      await qc.invalidateQueries({ queryKey: estimateKeys.detail(estimateId) })
      onConfirmed()
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setError('This estimate is no longer waiting for confirmation. Refreshing…')
        void qc.invalidateQueries({ queryKey: estimateKeys.detail(estimateId) })
      } else if (e instanceof ApiError && e.status === 400) {
        setError(`Some codes were rejected: ${flatten(e.details) || e.message}`)
      } else setError(errorMessage(e))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Card title="Confirm industry codes">
      <p className="mb-3 text-sm text-slate-600">
        Check the codes proposed for each geography. Mark a code as niche when only part of the industry is in scope; a
        niche-share assumption is then added.
      </p>
      {list.length === 0 ? (
        <EmptyState title="No codes selected" description="Search for codes below and add at least one." />
      ) : (
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-slate-500">
            <tr>
              <th className="py-1">Geography</th>
              <th>Code</th>
              <th>Title</th>
              <th>Confidence</th>
              <th>Niche</th>
              <th>
                <span className="sr-only">Remove</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {list.map((r) => (
              <tr key={key(r)}>
                <td className="py-2">{r.geography}</td>
                <td className="font-mono text-xs">
                  {r.code} <span className="text-slate-400">{r.system}</span>
                </td>
                <td>{r.title}</td>
                <td>{r.confidence ? formatPercent(r.confidence, 0) : <Badge>Added</Badge>}</td>
                <td>
                  <input
                    type="checkbox"
                    aria-label={`Niche: ${r.code} ${r.title}`}
                    checked={r.is_niche}
                    onChange={(e) => update(key(r), { is_niche: e.target.checked })}
                  />
                </td>
                <td className="text-right">
                  <Button variant="ghost" size="sm" aria-label={`Remove ${r.code}`} onClick={() => remove(key(r))}>
                    <Trash2 className="size-4" aria-hidden />
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <CodeSearch geographies={[...systems.keys()]} systems={systems} onAdd={add} />

      {error && (
        <p role="alert" className="mt-3 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {error}
        </p>
      )}
      <div className="mt-4 flex justify-end">
        <Button onClick={confirm} loading={submitting} disabled={list.length === 0}>
          Confirm codes and continue
        </Button>
      </div>
    </Card>
  )
}

function flatten(details: unknown): string {
  if (!details || typeof details !== 'object') return ''
  return Object.values(details as Record<string, unknown>)
    .flat(3)
    .filter((v) => typeof v === 'string')
    .join(' ')
}

function CodeSearch({
  geographies,
  systems,
  onAdd,
}: {
  geographies: string[]
  systems: Map<string, string>
  onAdd(r: Row): void
}) {
  const [geo, setGeo] = useState(geographies[0] ?? '')
  const [geoText, setGeoText] = useState('')
  const [qInput, setQInput] = useState('')
  const [q, setQ] = useState('')
  useEffect(() => {
    const t = setTimeout(() => setQ(qInput.trim()), 300)
    return () => clearTimeout(t)
  }, [qInput])
  const geography = geographies.length ? geo : geoText.trim().toUpperCase()
  const system = systems.get(geography)

  const results = useQuery({
    queryKey: ['taxonomy', 'search', q, system],
    queryFn: ({ signal }) => searchCodes(q, system, 10, signal),
    enabled: q.length >= 2,
  })

  return (
    <div className="mt-4 space-y-2 border-t border-slate-200 pt-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        {geographies.length ? (
          <select aria-label="Geography" value={geo} onChange={(e) => setGeo(e.target.value)} className="rounded-md border border-slate-300 px-2 py-1.5">
            {geographies.map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
        ) : (
          <input aria-label="Geography" placeholder="US" value={geoText} onChange={(e) => setGeoText(e.target.value)} className="w-20 rounded-md border border-slate-300 px-2 py-1.5" />
        )}
        <div className="relative flex-1">
          <Search className="absolute top-2 left-2 size-4 text-slate-400" aria-hidden />
          <input
            type="search"
            aria-label="Search industry codes"
            placeholder="Search other codes, e.g. crop spraying"
            value={qInput}
            onChange={(e) => setQInput(e.target.value)}
            className="w-full rounded-md border border-slate-300 py-1.5 pr-2 pl-8"
          />
        </div>
      </div>
      {results.isFetching && <Spinner label="Searching…" />}
      {results.isError && <p className="text-sm text-red-600">{errorMessage(results.error)}</p>}
      {results.data && (
        <ul className="max-h-60 divide-y divide-slate-100 overflow-y-auto text-sm" aria-label="Search results">
          {results.data.results.length === 0 && <li className="py-2 text-slate-500">No matching codes.</li>}
          {results.data.results.map((c) => (
            <li key={`${c.system}|${c.code}`} className="flex items-center gap-2 py-1.5">
              <span className="font-mono text-xs">{c.code}</span>
              <span className="flex-1">{c.title}</span>
              <span className="text-xs text-slate-400">{c.system}</span>
              <Button
                size="sm"
                variant="secondary"
                disabled={!geography}
                aria-label={`Add ${c.code} ${c.title}`}
                onClick={() => onAdd({ geography, system: c.system, code: c.code, title: c.title, is_niche: false })}
              >
                <Plus className="size-4" aria-hidden />
                Add
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
