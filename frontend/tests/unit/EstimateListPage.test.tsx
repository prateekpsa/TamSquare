import { screen } from '@testing-library/react'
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
})
