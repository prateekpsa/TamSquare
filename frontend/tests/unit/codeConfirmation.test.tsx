import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, apiFetch } from '../../src/api/client'
import { CodeConfirmation } from '../../src/features/estimates/components/CodeConfirmation'

vi.mock('../../src/api/client', async (orig) => ({
  ...(await orig<typeof import('../../src/api/client')>()),
  apiFetch: vi.fn(),
}))
const fetchMock = vi.mocked(apiFetch)
afterEach(cleanup)

const MAPPINGS = [
  { id: 'cm1', geography: 'FR', system: 'NACE', code: 'C28.25', title: 'Manufacture of cooling equipment', confidence: '0.82', is_niche: true, confirmed: false },
  { id: 'cm2', geography: 'FR', system: 'PRODCOM', code: '28.25.13.80', title: 'Heat pumps', confidence: '0.40', is_niche: false, confirmed: false },
]
const SEARCH = [
  { system: 'NACE', code: 'C28.29', title: 'Other general-purpose machinery', level: 4, score: '0.9' },
  { system: 'NACE', code: 'C28.30', title: 'Agricultural machinery', level: 4, score: '0.8' },
]

function setup() {
  fetchMock.mockImplementation(async (path, o) => {
    if (o?.method === 'POST') return {}
    if (String(path).includes('/taxonomy/')) return { results: SEARCH }
    return { results: MAPPINGS }
  })
  const onConfirmed = vi.fn()
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <CodeConfirmation estimateId="e1" onConfirmed={onConfirmed} />
    </QueryClientProvider>,
  )
  return { onConfirmed }
}

const posted = () => fetchMock.mock.calls.find(([, o]) => o?.method === 'POST')?.[1]?.body as { mappings: unknown[] }

describe('CodeConfirmation', () => {
  beforeEach(() => fetchMock.mockReset())

  it('shows proposals in a table with an h2, confidence text and a niche switch per row', async () => {
    setup()
    expect(screen.getByRole('status')).toHaveTextContent(/loading proposed codes/i)
    expect(await screen.findByText('C28.25')).toBeVisible()
    expect(screen.getByRole('heading', { level: 2, name: 'Confirm industry codes' })).toBeInTheDocument()
    const table = screen.getByRole('table')
    expect(within(table).getByText('82%')).toBeInTheDocument()
    expect(within(table).getByText('High')).toBeInTheDocument()
    expect(within(table).getByText('40%')).toBeInTheDocument()
    expect(within(table).getByText('Low')).toBeInTheDocument()
    const niche = screen.getByRole('switch', { name: /Niche: C28\.25/ })
    expect(niche).toBeChecked()
    expect(screen.getByRole('switch', { name: /Niche: 28\.25\.13\.80/ })).not.toBeChecked()
    expect(screen.getByText('2 codes selected, 1 niche')).toBeInTheDocument()
  })

  it('says why each code was proposed: buyer or seller, stage, and whether it is counted', async () => {
    fetchMock.mockImplementation(async () => ({
      results: [
        { ...MAPPINGS[0], role: 'buyer', stage: null, counted: null, why: 'Buyer industry: the businesses that buy the product.' },
        { ...MAPPINGS[1], role: 'seller', stage: 'retailer', counted: false, why: 'Not counted in the supply-side method.' },
        { id: 'cm3', geography: 'FR', system: 'NACE', code: 'C99', title: 'Added', confidence: '0.5', is_niche: false, confirmed: false, role: null, why: 'Added by you.' },
      ],
    }))
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <CodeConfirmation estimateId="e1" onConfirmed={vi.fn()} />
      </QueryClientProvider>,
    )
    const table = await screen.findByRole('table')
    expect(within(table).getByText('Buyer')).toBeInTheDocument()
    expect(within(table).getByText('Seller · retailer · not counted')).toBeInTheDocument()
    expect(within(table).getByText('Not counted in the supply-side method.')).toBeInTheDocument()
    expect(within(table).queryByText('Added by you.')).not.toBeInTheDocument()
  })

  it('toggles niche, removes a row and posts the edited list', async () => {
    const { onConfirmed } = setup()
    await userEvent.click(await screen.findByRole('switch', { name: /Niche: 28\.25\.13\.80/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Remove C28.25' }))
    expect(screen.queryByText('C28.25')).not.toBeInTheDocument()
    expect(screen.getByText('1 code selected, 1 niche')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Confirm codes and continue' }))
    await waitFor(() => expect(onConfirmed).toHaveBeenCalled())
    expect(posted().mappings).toEqual([{ geography: 'FR', system: 'PRODCOM', code: '28.25.13.80', is_niche: true }])
  })

  it('code search is a keyboard-usable combobox: arrows, Enter adds, Escape closes', async () => {
    setup()
    await screen.findByText('C28.25')
    const box = screen.getByRole('combobox', { name: 'Search industry codes' })
    expect(box).toHaveAttribute('aria-expanded', 'false')
    await userEvent.type(box, 'machinery')
    const list = await screen.findByRole('listbox', { name: 'Search results' })
    expect(box).toHaveAttribute('aria-expanded', 'true')
    expect(box).toHaveAttribute('aria-controls', list.id)
    await screen.findByRole('option', { name: /C28\.29/ })
    await userEvent.keyboard('{ArrowDown}{ArrowDown}')
    const second = screen.getByRole('option', { name: /C28\.30/ })
    expect(box).toHaveAttribute('aria-activedescendant', second.id)
    expect(second).toHaveAttribute('aria-selected', 'true')
    await userEvent.keyboard('{Enter}')
    expect(within(screen.getByRole('table')).getByText('C28.30')).toBeInTheDocument()
    expect(screen.getByText('3 codes selected, 1 niche')).toBeInTheDocument()
    await userEvent.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox')).not.toBeInTheDocument())
    expect(box).toHaveAttribute('aria-expanded', 'false')
    expect(box).toHaveFocus()
  })

  it('shows a server rejection in an alert callout in the confirm bar', async () => {
    setup()
    await screen.findByText('C28.25')
    fetchMock.mockImplementation(async (_p, o) => {
      if (o?.method === 'POST') throw new ApiError(400, 'invalid', 'Bad', { mappings: ['Unknown code C28.25.'] })
      return { results: MAPPINGS }
    })
    await userEvent.click(screen.getByRole('button', { name: 'Confirm codes and continue' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Some codes were rejected: Unknown code C28.25.')
  })

  it('moves focus to the neighbouring row after a removal, and to the search box after the last one', async () => {
    setup()
    await screen.findByText('C28.25')
    await userEvent.click(screen.getByRole('button', { name: 'Remove C28.25' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Remove 28.25.13.80' })).toHaveFocus())
    await userEvent.click(screen.getByRole('button', { name: 'Remove 28.25.13.80' }))
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Search industry codes' })).toHaveFocus())
  })

  it('locks the whole form while the codes are being confirmed', async () => {
    let release!: () => void
    fetchMock.mockImplementation(async (path, o) => {
      if (o?.method === 'POST') await new Promise<void>((r) => (release = r))
      return String(path).includes('/taxonomy/') ? { results: SEARCH } : { results: MAPPINGS }
    })
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <CodeConfirmation estimateId="e1" onConfirmed={vi.fn()} />
      </QueryClientProvider>,
    )
    await screen.findByText('C28.25')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm codes and continue' }))
    await waitFor(() => expect(screen.getByRole('switch', { name: /Niche: C28\.25/ })).toBeDisabled())
    expect(screen.getByRole('button', { name: 'Remove C28.25' })).toBeDisabled()
    expect(screen.getByRole('combobox', { name: 'Search industry codes' })).toBeDisabled()
    release()
  })

  it('keeps the confidence level as text for phones and the niche label for screen readers', async () => {
    setup()
    await screen.findByText('C28.25')
    // The percentage and the bar are hidden on narrow screens by CSS only; the level is always visible.
    expect(screen.getByText('82%')).toHaveClass('max-sm:sr-only')
    expect(screen.getByText('High')).not.toHaveClass('max-sm:sr-only')
    expect(screen.getAllByText('Part of industry')[0]).toHaveClass('max-sm:sr-only')
  })
})
