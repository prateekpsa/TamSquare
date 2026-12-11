import { act, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/auth/usePermissions', () => ({
  usePermissions: () => ({ has: () => true, isAdmin: false, roles: ['analyst'] }),
}))
const { default: EstimateListPage } = await import('../../src/features/estimates/pages/EstimateListPage')
const { json, mockFetch, renderWithProviders } = await import('./helpers')

describe('EstimateListPage', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('shows the empty state', async () => {
    mockFetch(() => json(200, { results: [], next_cursor: null, previous_cursor: null }))
    renderWithProviders(<EstimateListPage />)
    expect(await screen.findByText('No estimates yet')).toBeInTheDocument()
  })

  it('shows the error state with the request ID', async () => {
    mockFetch(() => json(503, { error: { code: 'dependency_unavailable', message: 'Database unavailable.', request_id: 'r-9' } }))
    renderWithProviders(<EstimateListPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Database unavailable.')
    expect(screen.getByText(/r-9/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('renders headline TAM and grade', async () => {
    mockFetch(() =>
      json(200, {
        results: [
          {
            id: 'e1',
            question: 'TAM for veterinary software',
            status: 'completed',
            confidentiality: 'internal',
            current_revision: 1,
            headline: { measure: 'TAM', base: '158600000.000000', currency: 'USD', grade: 'B' },
            created_by: { id: 'u', display_name: 'Prateek' },
            created_at: '2026-12-10T09:05:11Z',
            completed_at: null,
          },
        ],
        next_cursor: 'abc',
        previous_cursor: null,
      }),
    )
    renderWithProviders(<EstimateListPage />)
    expect(await screen.findByText('TAM USD 158.6M')).toBeInTheDocument()
    expect(screen.getByText('Grade B')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Load more' })).toBeInTheDocument()
  })

  it('reads filters from the URL, sends them to the API, and clears them', async () => {
    const fetch = mockFetch(() => json(200, { results: [], next_cursor: null, previous_cursor: null }))
    renderWithProviders(<EstimateListPage />, { route: '/?status=running&q=vet&mine=true' })
    expect(await screen.findByText('No estimates match these filters')).toBeInTheDocument()
    const url = String(fetch.mock.calls[0][0])
    expect(url).toMatch(/status=running/)
    expect(url).toMatch(/q=vet/)
    expect(url).toMatch(/mine=true/)
    expect(screen.getByRole('searchbox', { name: 'Search questions' })).toHaveValue('vet')
    expect(screen.getByRole('switch', { name: 'Mine only' })).toHaveAttribute('aria-checked', 'true')

    await userEvent.click(screen.getAllByRole('button', { name: 'Clear filters' })[0])
    expect(await screen.findByText('No estimates yet')).toBeInTheDocument()
    expect(screen.getByRole('searchbox', { name: 'Search questions' })).toHaveValue('')
  })

  it('summarises the result count and marks running estimates as live', async () => {
    mockFetch(() =>
      json(200, {
        results: [
          {
            id: 'e2',
            question: 'Pending question',
            status: 'running',
            confidentiality: 'internal',
            current_revision: null,
            headline: null,
            created_by: { id: 'u', display_name: 'Prateek' },
            created_at: new Date().toISOString(),
            completed_at: null,
          },
        ],
        next_cursor: null,
        previous_cursor: null,
      }),
    )
    renderWithProviders(<EstimateListPage />)
    expect(await screen.findByText('Showing 1 estimate')).toBeInTheDocument()
    expect(screen.getByText('Updating live')).toBeInTheDocument()
    expect(screen.getByText('(updating live)')).toBeInTheDocument()
    expect(screen.getByText('Just now')).toBeInTheDocument()
  })

  const item = (id: string, status: string, confidentiality = 'internal') => ({
    id,
    question: `Question ${id}`,
    status,
    confidentiality,
    current_revision: null,
    headline: null,
    created_by: { id: 'u', display_name: 'Prateek' },
    created_at: new Date().toISOString(),
    completed_at: null,
  })

  it('shows confidentiality as the same badge the detail page uses, and the full question on hover', async () => {
    mockFetch(() => json(200, { results: [item('e1', 'completed', 'confidential')], next_cursor: null, previous_cursor: null }))
    renderWithProviders(<EstimateListPage />)
    const link = await screen.findByRole('link', { name: 'Question e1' })
    expect(link).toHaveAttribute('title', 'Question e1')
    expect(screen.getByText('Confidential')).toHaveAttribute('title', expect.stringMatching(/owner and admins/i))
  })

  it('keeps refreshing running estimates by polling the first page only', async () => {
    const calls: string[] = []
    mockFetch((_m, url) => {
      calls.push(url)
      return url.includes('cursor=c2')
        ? json(200, { results: [item('e9', 'completed')], next_cursor: null, previous_cursor: null })
        : json(200, { results: [item('e1', 'running')], next_cursor: 'c2', previous_cursor: null })
    })
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      renderWithProviders(<EstimateListPage />)
      await userEvent.click(await screen.findByRole('button', { name: 'Load more' }))
      expect(await screen.findByRole('link', { name: 'Question e9' })).toBeInTheDocument()
      const before = calls.length
      await act(async () => {
        await vi.advanceTimersByTimeAsync(17_000)
      })
      const polled = calls.slice(before)
      expect(polled.length).toBeGreaterThanOrEqual(1)
      expect(polled.every((u) => !u.includes('cursor='))).toBe(true)
      // The second page is still on screen.
      expect(screen.getByRole('link', { name: 'Question e9' })).toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })
})
