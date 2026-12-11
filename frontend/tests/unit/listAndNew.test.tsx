import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { toast } from 'sonner'
import { afterEach, describe, expect, it, vi } from 'vitest'

let canCreate = true
vi.mock('../../src/auth/usePermissions', () => ({
  usePermissions: () => ({ has: () => canCreate, isAdmin: false, roles: ['analyst'] }),
}))
const { default: EstimateListPage } = await import('../../src/features/estimates/pages/EstimateListPage')
const { default: NewEstimatePage } = await import('../../src/features/estimates/pages/NewEstimatePage')
const { QuestionForm } = await import('../../src/features/estimates/components/QuestionForm')
const { json, mockFetch, renderWithProviders } = await import('./helpers')
const EXAMPLE = 'What is the market for cloud accounting software for SMEs in Germany?'

const row = (over: Record<string, unknown> = {}) => ({
  id: 'e1',
  question: 'TAM for veterinary software',
  status: 'completed',
  confidentiality: 'internal',
  current_revision: 1,
  headline: { measure: 'TAM', base: '158600000.000000', currency: 'USD', grade: 'B' },
  created_by: { id: 'u', display_name: 'Prateek' },
  created_at: '2026-12-10T09:05:11Z',
  completed_at: null,
  ...over,
})

describe('EstimateListPage (kit)', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    canCreate = true
  })

  it('shows a skeleton table in a status region while loading', () => {
    mockFetch(() => new Promise<Response>(() => {}))
    renderWithProviders(<EstimateListPage />)
    expect(screen.getByRole('status')).toHaveTextContent('Loading estimates…')
  })

  it('renders the results table with a link, status, owner and a dash for no headline', async () => {
    mockFetch(() =>
      json(200, {
        results: [row(), row({ id: 'e2', question: 'Pending question', status: 'running', headline: null })],
        next_cursor: null,
        previous_cursor: null,
      }),
    )
    renderWithProviders(<EstimateListPage />)
    const link = await screen.findByRole('link', { name: 'TAM for veterinary software' })
    expect(link).toHaveAttribute('href', '/estimates/e1')
    expect(screen.getByRole('columnheader', { name: 'Headline TAM' })).toBeInTheDocument()
    const pending = screen.getByRole('link', { name: 'Pending question' }).closest('tr')!
    expect(within(pending).getByText('—')).toBeInTheDocument()
    expect(within(pending).getByText('Running')).toBeInTheDocument()
    expect(screen.getAllByText('Prateek')).toHaveLength(2)
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument()
  })

  it('has a primary New estimate action and a Mine only switch that filters', async () => {
    const fetch = mockFetch(() => json(200, { results: [], next_cursor: null, previous_cursor: null }))
    renderWithProviders(<EstimateListPage />)
    expect(await screen.findByText('No estimates yet')).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: 'New estimate' })[0]).toHaveAttribute('href', '/estimates/new')
    const mine = screen.getByRole('switch', { name: 'Mine only' })
    await userEvent.click(mine)
    expect(mine).toHaveAttribute('aria-checked', 'true')
    expect(await screen.findByText('No estimates match these filters')).toBeInTheDocument()
    expect(fetch.mock.calls.some(([url]) => /mine=/.test(String(url)))).toBe(true)
  })

  it('hides New estimate without estimate.create', async () => {
    canCreate = false
    mockFetch(() => json(200, { results: [], next_cursor: null, previous_cursor: null }))
    renderWithProviders(<EstimateListPage />)
    expect(await screen.findByText('No estimates yet')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'New estimate' })).not.toBeInTheDocument()
  })
})

describe('New estimate composer', () => {
  it('fills the question from an example chip and shows the counter', async () => {
    render(<QuestionForm onSubmit={vi.fn()} />)
    expect(screen.getByText('0/2000')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: EXAMPLE }))
    const box = screen.getByRole('textbox', { name: 'Question' })
    expect(box).toHaveValue(EXAMPLE)
    expect(box).toHaveFocus()
    expect(screen.getByText(`${EXAMPLE.length}/2000`)).toBeInTheDocument()
  })

  it('describes confidentiality and keeps Shift+Enter as a newline', async () => {
    const onSubmit = vi.fn()
    render(<QuestionForm onSubmit={onSubmit} />)
    // One description, of the chosen level; it follows the select.
    const select = screen.getByLabelText('Confidentiality')
    expect(select).toHaveAccessibleDescription('Everyone in your organisation can view this estimate.')
    await userEvent.selectOptions(select, 'confidential')
    expect(select).toHaveAccessibleDescription(/Only you and admins can view it.*Runs take longer/)
    await userEvent.type(screen.getByRole('textbox', { name: 'Question' }), 'Line one here{Shift>}{Enter}{/Shift}two')
    expect(screen.getByRole('textbox', { name: 'Question' })).toHaveValue('Line one here\ntwo')
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('shows a failed send inline only, on a Send button that has a visible name', async () => {
    const toastError = vi.spyOn(toast, 'error')
    mockFetch(() => json(429, { error: { code: 'throttled', message: 'Slow down.', request_id: 'r' } }))
    renderWithProviders(<NewEstimatePage />)
    await userEvent.type(screen.getByRole('textbox', { name: 'Question' }), 'TAM for drone crop spraying in India, 2026')
    const send = screen.getByRole('button', { name: 'Send' })
    expect(send).not.toHaveAttribute('aria-label')
    await userEvent.click(send)
    expect(await screen.findByRole('alert')).toHaveTextContent('You have reached the estimate limit. Try again later.')
    expect(toastError).not.toHaveBeenCalled()
    vi.unstubAllGlobals()
  })

  it('says each hint once: the page describes the question, the form only how to send it', () => {
    renderWithProviders(<NewEstimatePage />)
    expect(screen.getByText('Enter to send, Shift+Enter for a new line.')).toBeInTheDocument()
    expect(screen.queryByText(/be specific about the product/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/local model/i)).not.toBeInTheDocument() // only the chosen level is described
    expect(screen.getByRole('option', { name: 'Confidential' })).toBeInTheDocument()
  })

  it('renders the page header and the composer', () => {
    renderWithProviders(<NewEstimatePage />)
    expect(screen.getByRole('heading', { level: 1, name: 'New estimate' })).toBeInTheDocument()
    expect(screen.getByRole('form', { name: 'Ask a market-sizing question' })).toBeInTheDocument()
  })

  it('tells viewers they cannot create estimates', () => {
    canCreate = false
    renderWithProviders(<NewEstimatePage />)
    expect(screen.getByText('Your role can view estimates but not create them.')).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Question' })).not.toBeInTheDocument()
    canCreate = true
  })
})
