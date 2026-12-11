import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { apiFetch } from '../../src/api/client'
import type { MethodTree as Tree } from '../../src/api/types'
import KeyAssumptions from '../../src/features/estimates/components/KeyAssumptions'
import MethodTree from '../../src/features/estimates/components/MethodTree'
import Narrative from '../../src/features/estimates/components/Narrative'
import ResultCards from '../../src/features/estimates/components/ResultCards'
import SourceLedger from '../../src/features/estimates/components/SourceLedger'
import { formatUnitRange, formatUnitValue } from '../../src/features/estimates/components/valueFormat'

vi.mock('../../src/api/client', async (orig) => ({
  ...(await orig<typeof import('../../src/api/client')>()),
  apiFetch: vi.fn(),
}))
const fetchMock = vi.mocked(apiFetch)
afterEach(cleanup)
beforeEach(() => {
  fetchMock.mockReset()
})

const wrap = (ui: ReactNode) => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>)
}
const r = (low: string, base: string, high: string) => ({ low, base, high })

describe('formatUnitValue / formatUnitRange', () => {
  it('says the unit once and never prints "money"', () => {
    expect(formatUnitValue('1200', { unit: 'money', currency: 'USD' })).toBe('USD 1,200')
    expect(formatUnitValue('1200', { unit: 'money' })).toBe('1,200')
    expect(formatUnitRange('25', '50', { unit: 'percent' })).toBe('25–50%')
    expect(formatUnitRange('1000', '2500', { unit: 'money', currency: 'EUR' })).toBe('EUR 1,000–2,500')
    expect(formatUnitRange('3', '9', { unit: 'seats' })).toBe('3–9 seats')
    expect(formatUnitRange('x', '9', { unit: 'count' })).toBe('—')
  })
})

describe('KeyAssumptions', () => {
  const rows = [
    { id: 'a1', key: 'arpa', label: 'Revenue per customer', unit: 'money', currency: 'USD', range: r('900.000000', '1200.000000', '1500.000000'), rationale: '', origin: 'agent', version: 1, supporting_fact_ids: [] },
    { id: 'a2', key: 'adoption', label: 'Adoption', unit: 'percent', currency: null, range: r('25.000000', '35.000000', '50.000000'), rationale: '', origin: 'agent', version: 1, supporting_fact_ids: [] },
  ]

  it('shows values with their units, not "1,200 money"', async () => {
    fetchMock.mockResolvedValue(rows)
    wrap(<KeyAssumptions estimateId="e1" onOpen={vi.fn()} />)
    const table = await screen.findByRole('table', { name: /assumptions behind the results/i })
    expect(within(table).getByText('USD 1,200')).toBeInTheDocument()
    expect(within(table).getByText('USD 900–1,500')).toBeInTheDocument()
    expect(within(table).getByText('35%')).toBeInTheDocument()
    expect(within(table).getByText('25–50%')).toBeInTheDocument()
    expect(table).not.toHaveTextContent(/money/)
  })

  it('shows a skeleton while loading and an error with Try again when it fails', async () => {
    let fail: ((e: Error) => void) | undefined
    fetchMock.mockImplementation(() => new Promise((_, rej) => (fail = rej)))
    wrap(<KeyAssumptions estimateId="e1" onOpen={vi.fn()} />)
    expect(screen.getByRole('status')).toHaveTextContent(/loading key assumptions/i)
    expect(screen.getByRole('heading', { level: 2, name: 'Key assumptions' })).toBeInTheDocument()
    await waitFor(() => expect(fail).toBeDefined())
    fail?.(new Error('down'))
    expect(await screen.findByRole('alert')).toHaveTextContent(/could not load the assumptions/i)
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })
})

describe('ResultCards', () => {
  it('uses one column until the md breakpoint', () => {
    render(<ResultCards results={[{ measure: 'TAM', range: r('1', '2', '3'), currency: 'USD', grade: 'B' }]} />)
    const list = screen.getByRole('list', { name: 'Market size results' })
    expect(list).toHaveClass('md:grid-cols-3')
    expect(list).not.toHaveClass('sm:grid-cols-3')
  })
})

describe('Narrative', () => {
  it('wraps report tables so a wide one scrolls inside its own box', () => {
    const { container } = render(<Narrative html="<table><thead><tr><th>A</th></tr></thead><tbody><tr><td>1</td></tr></tbody></table>" onRef={vi.fn()} />)
    expect(container.querySelector('.narrative-scroll > table')).not.toBeNull()
  })

  it('does not parse the report again when the page re-renders with the same text', () => {
    const parse = vi.spyOn(DOMParser.prototype, 'parseFromString')
    const onRef = vi.fn()
    const tiers = {}
    const { rerender } = render(<Narrative html="<p>One</p>" onRef={onRef} factTiers={tiers} />)
    const first = parse.mock.calls.length
    rerender(<Narrative html="<p>One</p>" stale={false} onRef={onRef} factTiers={tiers} />)
    expect(parse.mock.calls.length).toBe(first)
    rerender(<Narrative html="<p>Two</p>" onRef={onRef} factTiers={tiers} />)
    expect(parse.mock.calls.length).toBe(first + 1)
    parse.mockRestore()
  })
})

const TREE: Tree = {
  revision: 1,
  measures: [
    {
      measure: 'TAM',
      methods: [
        {
          method: 'bottom_up',
          formula_id: 'a_x_b',
          status: 'ok',
          range: r('1', '2', '3'),
          weight: '1',
          grade: 'B',
          root: {
            node_id: 'n0',
            label: 'Level zero',
            expression: 'a × b',
            range: r('1', '2', '3'),
            inputs: [
              { role: 'firm_count', kind: 'fact', id: 'f1', label: 'Firms', value: '2400000', tier: 'A' },
              {
                role: 'sub',
                kind: 'node',
                id: 'n1',
                label: 'Level one',
                node: {
                  node_id: 'n1',
                  label: 'Level one',
                  expression: 'c × d',
                  range: r('1', '1', '1'),
                  inputs: [
                    {
                      role: 'deep',
                      kind: 'node',
                      id: 'n2',
                      label: 'Level two',
                      node: {
                        node_id: 'n2',
                        label: 'Level two',
                        expression: 'e × f',
                        range: r('1', '1', '1'),
                        inputs: [{ role: 'leaf', kind: 'fact', id: 'f2', label: 'Deep fact', value: '5', tier: 'B' }],
                      },
                    },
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
  function serve() {
    fetchMock.mockImplementation(async (path) => {
      const p = String(path)
      if (p.includes('/method-tree')) return TREE
      if (p === '/facts/f1') return { id: 'f1', unit: 'money', currency: 'EUR' }
      return []
    })
  }

  it('opens the first two levels only, and Expand all opens the rest', async () => {
    serve()
    wrap(<MethodTree estimateId="e1" onOpenFact={vi.fn()} onOpenAssumption={vi.fn()} />)
    expect(await screen.findByRole('button', { name: 'Level zero' })).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('button', { name: 'Level one' })).toHaveAttribute('aria-expanded', 'true')
    const two = screen.getByRole('button', { name: 'Level two' })
    expect(two).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('button', { name: 'Deep fact' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /expand all/i }))
    expect(await screen.findByRole('button', { name: 'Deep fact' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /collapse all/i }))
    expect(screen.getByRole('button', { name: 'Level zero' })).toHaveAttribute('aria-expanded', 'false')
  })

  it('writes roles in sentence case and gives fact values their unit', async () => {
    serve()
    wrap(<MethodTree estimateId="e1" onOpenFact={vi.fn()} onOpenAssumption={vi.fn()} />)
    expect(await screen.findByText('Firm count')).toBeInTheDocument()
    expect(screen.getByText('Firm count')).not.toHaveClass('uppercase')
    await waitFor(() => expect(screen.getByText('EUR 2,400,000')).toBeInTheDocument())
  })
})

describe('SourceLedger', () => {
  const LEDGER: Tree = {
    revision: 1,
    measures: [
      {
        measure: 'TAM',
        methods: [
          {
            method: 'top_down',
            formula_id: 'x',
            status: 'ok',
            range: r('1', '2', '3'),
            weight: '1',
            grade: 'B',
            root: {
              node_id: 'n',
              label: 'Root',
              expression: 'x',
              range: r('1', '2', '3'),
              inputs: [
                { role: 'a', kind: 'fact', id: 'f1', label: 'Count of firms', value: '9000', tier: 'A' },
                { role: 'b', kind: 'fact', id: 'f2', label: 'Price', value: '50', tier: 'B' },
                { role: 'c', kind: 'fact', id: 'f3', label: 'Other count', value: '100', tier: 'A' },
              ],
            },
          },
        ],
      },
    ],
  }
  const fact = (id: string, unit: string, currency: string | null = null) => ({
    id, label: id, value: '1', unit, currency, period: { label: '2024' }, geography: 'DE', tier: 'A',
    source: { slug: 's', name: 'Src', publisher: 'Pub', licence_name: 'CC', attribution_text: '' },
    release_date: '2025-01-01', source_url: null, extraction: null,
  })
  function serve() {
    fetchMock.mockImplementation(async (path) => {
      const p = String(path)
      if (p.includes('/method-tree')) return LEDGER
      if (p === '/facts/f1') return fact('f1', 'count')
      if (p === '/facts/f2') return fact('f2', 'money', 'USD')
      if (p === '/facts/f3') return fact('f3', 'count')
      return []
    })
  }

  it('renders the table or the cards, never both', async () => {
    serve()
    wrap(<SourceLedger estimateId="e1" onOpenFact={vi.fn()} />)
    expect(await screen.findByRole('table', { name: /source ledger/i })).toBeInTheDocument()
    // jsdom reports "wide"; the card list and the mobile sort control are not in the DOM at all.
    expect(screen.queryByRole('list')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Sort by')).not.toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Count of firms' })).toHaveLength(1)
  })

  it('sorts by value within each unit, so counts are not mixed with money', async () => {
    serve()
    wrap(<SourceLedger estimateId="e1" onOpenFact={vi.fn()} />)
    await screen.findByRole('table')
    await waitFor(() => expect(screen.getAllByText(/^\d/).length).toBeGreaterThan(0))
    await userEvent.click(await screen.findByRole('button', { name: /^Value/ }))
    await waitFor(() => {
      const names = within(screen.getByRole('table')).getAllByRole('button').filter((b) => !/^Value|Figure|Tier|Release/.test(b.textContent ?? '')).map((b) => b.textContent)
      // Grouped by unit ("count" before "USD"); within the counts, ascending by value (100 before 9000).
      expect(names).toEqual(['Other count', 'Count of firms', 'Price'])
    })
  })

  it('shows an error state with Try again when the tree cannot be loaded', async () => {
    fetchMock.mockRejectedValue(new Error('nope'))
    wrap(<SourceLedger estimateId="e1" onOpenFact={vi.fn()} />)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(/could not load the sources/i)
    expect(within(alert).getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })
})
