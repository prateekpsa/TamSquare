import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { apiFetch } from '../../src/api/client'
import type { Estimate } from '../../src/api/types'
import EstimateDetailPage from '../../src/features/estimates/pages/EstimateDetailPage'

vi.mock('../../src/api/client', async (orig) => ({
  ...(await orig<typeof import('../../src/api/client')>()),
  apiFetch: vi.fn(),
}))
vi.mock('../../src/auth/AuthProvider', () => ({
  useAuth: () => ({ user: { id: 'u1', email: 'a@x', display_name: 'Ana Analyst', roles: ['analyst'], permissions: [] } }),
}))
const fetchMock = vi.mocked(apiFetch)

afterEach(cleanup)

const range = (low: string, base: string, high: string) => ({ low, base, high })
const doneStep = (step: string) => ({ step, status: 'succeeded', started_at: '2026-12-10T09:00:00Z', finished_at: '2026-12-10T09:01:00Z', detail: null })

const completed: Estimate = {
  id: 'e1',
  question: 'Cloud accounting software for SMEs in Germany',
  spec: null,
  status: 'completed',
  confidentiality: 'internal',
  current_revision: 2,
  steps: [doneStep('parse_question'), { ...doneStep('calculate'), detail: { methods: 2 } }],
  results: [
    { measure: 'TAM', range: range('120000000', '158600000', '190000000'), currency: 'USD', grade: 'B' },
    { measure: 'SAM', range: range('50000000', '60000000', '70000000'), currency: 'USD', grade: 'C' },
  ],
  narrative: {
    html: '<p>TAM is <span data-ref="result:TAM.base">USD 158.6M</span> from <span data-ref="fact:f1">2.4M SMEs</span> and <span data-ref="assumption:a1">35% adoption</span>.</p>',
    stale: false,
  },
  published_comparisons: [
    { fact_id: 'f9', publisher: 'Analyst Co', title: 'SaaS report', value: '200000000', currency: 'USD', tier: 'D', scope_match: 'partial' },
  ],
  created_by: { id: 'u1', display_name: 'Ana Analyst' },
  created_at: '2026-12-10T09:00:00Z',
}

const tree = {
  revision: 2,
  measures: [
    {
      measure: 'TAM',
      methods: [
        {
          method: 'top_down', formula_id: 'td1', status: 'ok', range: range('1', '2', '3'), weight: '1', grade: 'B',
          root: {
            node_id: 'n1', label: 'TAM', expression: 'a*b', range: range('1', '2', '3'),
            inputs: [{ role: 'count', kind: 'fact', id: 'f1', label: 'SMEs in Germany', value: '2400000.000000', tier: 'A' }],
          },
        },
      ],
    },
  ],
}
const assumption = {
  id: 'a1', key: 'adoption_rate', label: 'Cloud adoption share', unit: 'percent', range: range('25.000000', '35.000000', '50.000000'),
  rationale: 'Vendor survey reports 31% current cloud use.', origin: 'agent', version: 2, supporting_fact_ids: [],
}
const fact = {
  id: 'f1', label: 'SMEs in Germany', value: '2400000', unit: 'count', currency: null, period: { label: '2024', start: '', end: '' },
  geography: 'DE', industry_code: null, tier: 'A',
  source: { slug: 'eurostat', name: 'Eurostat SBS', publisher: 'Eurostat', licence_name: 'CC BY 4.0', attribution_text: '' },
  dataset: null, series_id: null, source_url: null, extraction: { method: 'api', path: null, quote: null, page_ref: null },
  release_date: '2025-06-30', retrieved_at: '2026-12-10T09:00:00Z', snapshot: null, report: null, status: 'active',
}

function serve(estimate: Estimate) {
  fetchMock.mockImplementation(async (path, o) => {
    const p = String(path)
    if (o?.method === 'POST' && p.endsWith('/cancel')) return {}
    if (p.startsWith('/estimates/e1/method-tree')) return tree
    if (p === '/estimates/e1/assumptions') return [assumption]
    if (p === '/facts/f1') return fact
    if (p === '/estimates/e1') return estimate
    return []
  })
}

function Loc() {
  const l = useLocation()
  return <output data-testid="loc">{l.pathname + l.search}</output>
}

function renderPage(route = '/estimates/e1') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[route]}>
        <Routes>
          <Route path="/estimates/:id" element={<><EstimateDetailPage /><Loc /></>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('EstimateDetailPage (completed)', () => {
  beforeEach(() => {
    fetchMock.mockReset()
    serve(completed)
  })

  it('shows the header, overview tab and keeps headings in order', async () => {
    renderPage()
    expect(await screen.findByRole('heading', { level: 1, name: completed.question })).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Breadcrumb' })).toHaveTextContent('Estimates')
    expect(screen.getByText('Completed')).toBeInTheDocument()
    expect(screen.getByText('Internal')).toBeInTheDocument()
    expect(screen.getByText(/Ana Analyst · Created .* · Revision 2/)).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Overview' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('heading', { level: 2, name: 'Results' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 3, name: 'TAM' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2, name: 'Report' })).toBeInTheDocument()
    expect(await screen.findByText('Cloud adoption share')).toBeInTheDocument()
    expect(screen.getByText('cross-check only')).toBeInTheDocument()
  })

  it('syncs the tab with ?tab= and falls back to overview for unknown values', async () => {
    renderPage('/estimates/e1?tab=nonsense')
    expect(await screen.findByRole('tab', { name: 'Overview' })).toHaveAttribute('aria-selected', 'true')
    await userEvent.click(screen.getByRole('tab', { name: 'Activity' }))
    expect(screen.getByTestId('loc')).toHaveTextContent('/estimates/e1?tab=activity')
    const log = screen.getByRole('table', { name: /pipeline step log/i })
    expect(within(log).getByText('Calculate')).toBeInTheDocument()
    expect(within(log).getByText('methods: 2')).toBeInTheDocument()
  })

  it('deep-links to the Sources ledger built from method-tree facts', async () => {
    renderPage('/estimates/e1?tab=sources')
    const ledger = await screen.findByRole('table', { name: /source ledger/i })
    expect(within(ledger).getByRole('button', { name: 'SMEs in Germany' })).toBeInTheDocument()
    expect(await within(ledger).findByText('Eurostat')).toBeInTheDocument()
    expect(within(ledger).getByText('CC BY 4.0')).toBeInTheDocument()
    expect(within(ledger).getByText('30 Jun 2025')).toBeInTheDocument()
  })

  it('an assumption reference in the report switches tab and focuses the assumption', async () => {
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: '35% adoption' }))
    expect(screen.getByRole('tab', { name: 'Assumptions' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByTestId('loc')).toHaveTextContent('tab=assumptions')
    await waitFor(() => expect(document.activeElement?.id).toBe('assumption-a1'))
  })

  it('a result reference focuses the result card', async () => {
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'USD 158.6M' }))
    await waitFor(() => expect(document.activeElement?.id).toBe('result-TAM'))
  })
})

describe('EstimateDetailPage (other statuses)', () => {
  beforeEach(() => fetchMock.mockReset())

  it('explains a failure from error_code and keeps the step timeline', async () => {
    serve({
      ...completed,
      status: 'failed',
      error_code: 'insufficient_data',
      results: [],
      narrative: null,
      steps: [doneStep('parse_question'), { ...doneStep('calculate'), status: 'failed', detail: { reason: 'No official count' } }],
    })
    renderPage()
    expect(await screen.findByText("There wasn't enough reliable evidence to set a central value.")).toBeInTheDocument()
    expect(screen.getByText('Code: insufficient_data')).toBeInTheDocument()
    expect(screen.getByText('Details: No official count')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Start a new estimate' })).toHaveAttribute('href', '/estimates/new')
    expect(screen.getByRole('list', { name: 'Pipeline steps' })).toHaveTextContent(/Calculate.*\(failed\)/)
    expect(screen.queryByText(/This estimate is failed/)).not.toBeInTheDocument()
  })

  it('shows live progress with elapsed time and cancels through a confirm dialog', async () => {
    serve({ ...completed, status: 'running', results: [], narrative: null, steps: [doneStep('parse_question')] })
    renderPage()
    expect(await screen.findByText(/Elapsed \d+:\d{2}/)).toBeInTheDocument()
    expect(screen.getByText(/usually take several minutes/)).toBeInTheDocument()
    // jsdom has no EventSource, so the hook polls.
    expect(screen.getByText('Polling')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Cancel estimate' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Cancel this estimate?' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel estimate' }))
    await waitFor(() => expect(fetchMock.mock.calls.some(([p, o]) => o?.method === 'POST' && String(p).endsWith('/cancel'))).toBe(true))
  })
})
