import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, apiFetch } from '../../src/api/client'
import type { MethodTree as Tree } from '../../src/api/types'
import { collectFactInputs } from '../../src/features/estimates/components/factInputs'
import MethodTree from '../../src/features/estimates/components/MethodTree'
import SamSomSettings from '../../src/features/estimates/components/SamSomSettings'
import FactDrawer from '../../src/features/facts/components/FactDrawer'

vi.mock('../../src/api/client', async (orig) => ({
  ...(await orig<typeof import('../../src/api/client')>()),
  apiFetch: vi.fn(),
}))
vi.mock('../../src/auth/usePermissions', () => ({
  usePermissions: () => ({ roles: ['analyst'], isAdmin: false, has: () => true }),
}))
vi.mock('sonner', async (orig) => ({
  ...(await orig<typeof import('sonner')>()),
  toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }),
}))
const fetchMock = vi.mocked(apiFetch)

afterEach(cleanup)
beforeEach(() => {
  fetchMock.mockReset()
  vi.mocked(toast.success).mockReset()
})

const wrap = (ui: ReactNode) => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>)
}

const range = (low: string, base: string, high: string) => ({ low, base, high })
const TREE: Tree = {
  revision: 2,
  measures: [
    {
      measure: 'TAM',
      methods: [
        {
          method: 'bottom_up',
          formula_id: 'count_x_adoption_x_arpa',
          status: 'succeeded',
          range: range('1', '2', '3'),
          weight: '0.70',
          grade: 'B',
          root: {
            node_id: 'n1',
            label: 'TAM (bottom-up)',
            expression: 'firms × adoption',
            range: range('1', '2', '3'),
            inputs: [
              { role: 'firms', kind: 'fact', id: 'f1', label: 'SMEs in Germany', value: '2400000', tier: 'A' },
              { role: 'adoption', kind: 'assumption', id: 'a1', label: 'Cloud adoption share', range: range('25', '35', '50'), version: 2 },
              {
                role: 'sub',
                kind: 'node',
                id: 'n2',
                label: 'Sub',
                node: {
                  node_id: 'n2',
                  label: 'Sub total',
                  expression: 'a + b',
                  range: range('1', '1', '1'),
                  inputs: [
                    { role: 'again', kind: 'fact', id: 'f1', label: 'SMEs in Germany', value: '2400000', tier: 'A' },
                    { role: 'other', kind: 'fact', id: 'f2', label: 'Spend', value: '600', tier: 'C' },
                  ],
                },
              },
            ],
          },
        },
      ],
    },
  ],
}

describe('MethodTree', () => {
  it('shows method cards, opens facts and assumptions, and collapses nodes', async () => {
    fetchMock.mockResolvedValue(TREE)
    const onOpenFact = vi.fn()
    const onOpenAssumption = vi.fn()
    wrap(<MethodTree estimateId="e1" revision={2} onOpenFact={onOpenFact} onOpenAssumption={onOpenAssumption} />)
    expect(await screen.findByRole('heading', { level: 3, name: 'TAM' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2, name: 'How it was calculated' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 4, name: 'Bottom up' })).toBeInTheDocument()
    expect(screen.getByText('Count × Adoption × ARPA')).toHaveAttribute('title', 'count_x_adoption_x_arpa')
    expect(screen.getByText('Weight 70%')).toBeInTheDocument()
    expect(screen.getByText('Grade B')).toBeInTheDocument()
    expect(screen.getByText('Calculated')).toBeInTheDocument()

    await userEvent.click(screen.getAllByRole('button', { name: 'SMEs in Germany' })[0])
    expect(onOpenFact).toHaveBeenCalledWith('f1')
    await userEvent.click(screen.getByRole('button', { name: 'Cloud adoption share' }))
    expect(onOpenAssumption).toHaveBeenCalledWith('a1')

    const toggle = screen.getByRole('button', { name: 'TAM (bottom-up)' })
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    await userEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('button', { name: 'Cloud adoption share' })).not.toBeInTheDocument()
  })

  it('shows a retryable error', async () => {
    fetchMock.mockRejectedValue(new Error('boom'))
    wrap(<MethodTree estimateId="e1" onOpenFact={vi.fn()} onOpenAssumption={vi.fn()} />)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(/could not load the method tree/i)
    expect(within(alert).getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })
})

describe('collectFactInputs', () => {
  it('dedupes facts by id and records every use', () => {
    const facts = collectFactInputs(TREE)
    expect(facts.map((f) => f.id)).toEqual(['f1', 'f2'])
    expect(facts[0].uses).toEqual([
      { measure: 'TAM', method: 'bottom_up', role: 'firms' },
      { measure: 'TAM', method: 'bottom_up', role: 'again' },
    ])
    expect(facts[1]).toMatchObject({ label: 'Spend', value: '600', tier: 'C' })
  })
})

const FACT = {
  id: 'f1', label: 'SMEs in Germany', value: '2400000', unit: 'enterprises', currency: null,
  period: { label: '2024', start: '2024-01-01', end: '2024-12-31' }, geography: 'DE', industry_code: null, tier: 'A',
  source: { slug: 'eurostat', name: 'Eurostat SBS', publisher: 'Eurostat', licence_name: 'CC BY 4.0', attribution_text: '© EU' },
  dataset: null, series_id: null, source_url: 'https://ec.europa.eu/eurostat',
  extraction: { method: 'pdf_text', path: null, quote: 'There were 2.4 million SMEs.', page_ref: 'p. 4' },
  release_date: '2025-06-30', retrieved_at: '2026-11-02T10:06:00Z',
  snapshot: { id: 's1', content_sha256: 'ab12cd34ef56', retrieved_at: '2026-11-02T10:06:00Z' }, report: null, status: 'active',
}

function DrawerHarness() {
  const [factId, setFactId] = useState<string | null>(null)
  return (
    <>
      <button type="button" onClick={() => setFactId('f1')}>Open fact</button>
      <FactDrawer factId={factId} onClose={() => setFactId(null)} />
    </>
  )
}

describe('FactDrawer', () => {
  it('shows provenance, the quote and the snapshot, and returns focus on Escape', async () => {
    fetchMock.mockResolvedValue(FACT)
    const user = userEvent.setup()
    wrap(<DrawerHarness />)
    const opener = screen.getByRole('button', { name: 'Open fact' })
    await user.click(opener)
    const dialog = await screen.findByRole('dialog', { name: 'SMEs in Germany' })
    expect(within(dialog).getByText('Eurostat SBS')).toBeInTheDocument()
    expect(within(dialog).getByText('CC BY 4.0')).toBeInTheDocument()
    expect(within(dialog).getByText('Tier A', { exact: false, selector: 'span[title]' })).toBeInTheDocument()
    expect(dialog.querySelector('blockquote')).toHaveTextContent('There were 2.4 million SMEs.')
    expect(within(dialog).getByRole('link', { name: /download snapshot/i })).toHaveAttribute('href', expect.stringContaining('/facts/f1/snapshot'))
    expect(within(dialog).getByText('ab12cd34ef56')).toHaveAttribute('title', 'ab12cd34ef56')

    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    await waitFor(() => expect(opener).toHaveFocus())
  })
})

describe('SamSomSettings', () => {
  it('confirms a successful save with a toast', async () => {
    fetchMock.mockResolvedValue({ revision: 3, results: [] })
    wrap(<SamSomSettings estimateId="e1" currency="USD" />)
    await userEvent.type(screen.getByLabelText(/values/i), 'DE, FR')
    await userEvent.click(screen.getByRole('button', { name: 'Save SAM' }))
    await waitFor(() => expect(toast.success).toHaveBeenCalled())
    const put = fetchMock.mock.calls.find(([, o]) => o?.method === 'PUT')!
    expect(put[1]).toMatchObject({ body: { segments: [{ dimension: 'geography', values: ['DE', 'FR'] }] } })
    expect((put[1] as { body: { segments: object[] } }).body.segments[0]).not.toHaveProperty('share')
  })

  it('sends a segment share and rationale when entered (F1)', async () => {
    fetchMock.mockResolvedValue({ revision: 3, results: [] })
    wrap(<SamSomSettings estimateId="e1" currency="USD" />)
    await userEvent.type(screen.getByLabelText(/values/i), 'DE')
    await userEvent.type(document.getElementById('seg-share-0-low')!, '20')
    await userEvent.type(document.getElementById('seg-share-0-base')!, '30')
    await userEvent.type(document.getElementById('seg-share-0-high')!, '40')
    await userEvent.type(screen.getByLabelText('Rationale'), 'Only German-speaking buyers')
    await userEvent.click(screen.getByRole('button', { name: 'Save SAM' }))
    await waitFor(() => expect(toast.success).toHaveBeenCalled())
    const put = fetchMock.mock.calls.find(([, o]) => o?.method === 'PUT')!
    expect(put[1]).toMatchObject({
      body: { segments: [{ dimension: 'geography', values: ['DE'], share: { low: '20', base: '30', high: '40' }, rationale: 'Only German-speaking buyers' }] },
    })
  })

  it('rejects an invalid segment share before saving (F1)', async () => {
    wrap(<SamSomSettings estimateId="e1" currency="USD" />)
    await userEvent.type(screen.getByLabelText(/values/i), 'DE')
    await userEvent.type(document.getElementById('seg-share-0-low')!, '50')
    await userEvent.type(document.getElementById('seg-share-0-base')!, '30')
    await userEvent.type(document.getElementById('seg-share-0-high')!, '40')
    await userEvent.click(screen.getByRole('button', { name: 'Save SAM' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/low must not exceed base/i)
    expect(fetchMock.mock.calls.filter(([, o]) => o?.method === 'PUT')).toHaveLength(0)
  })

  it('shows an inline error when saving fails', async () => {
    fetchMock.mockRejectedValue(new ApiError(400, 'invalid', 'Revenue per customer is required'))
    wrap(<SamSomSettings estimateId="e1" currency="USD" />)
    for (const id of ['som-rev-low', 'som-rev-base', 'som-rev-high'])
      await userEvent.type(document.getElementById(id)!, '100')
    await userEvent.click(screen.getByRole('button', { name: 'Save SOM' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(/could not save settings/i)
    expect(alert).toHaveTextContent(/revenue per customer is required/i)
  })

  it('validates SOM input before saving', async () => {
    wrap(<SamSomSettings estimateId="e1" currency="USD" />)
    await userEvent.click(screen.getByRole('button', { name: 'Save SOM' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/non-negative numbers/i)
    expect(fetchMock.mock.calls.filter(([, o]) => o?.method === 'PUT')).toHaveLength(0)
  })
})
