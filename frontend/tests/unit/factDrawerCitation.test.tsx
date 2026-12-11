import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { apiFetch } from '../../src/api/client'
import type { Fact } from '../../src/api/types'
import FactDrawer from '../../src/features/facts/components/FactDrawer'

vi.mock('../../src/api/client', async (orig) => ({
  ...(await orig<typeof import('../../src/api/client')>()),
  apiFetch: vi.fn(),
}))
vi.mock('../../src/auth/usePermissions', () => ({
  usePermissions: () => ({ roles: ['viewer'], isAdmin: false, has: () => false }),
}))
vi.mock('sonner', async (orig) => ({
  ...(await orig<typeof import('sonner')>()),
  toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn() }),
}))
const fetchMock = vi.mocked(apiFetch)

const NOTICE = 'This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau.'
const FACT: Fact = {
  id: 'f1', label: 'Establishments, NAICS 5415', value: '1200', unit: 'count', currency: null,
  period: { label: '2023', start: '2023-01-01', end: '2023-12-31' }, geography: 'US', industry_code: null, tier: 'A',
  source: { slug: 'census_cbp', name: 'Census CBP', publisher: 'U.S. Census Bureau', licence_name: 'Public domain', attribution_text: NOTICE },
  dataset: null, series_id: null, source_url: 'https://www.census.gov/cbp',
  citation: {
    text: `U.S. Census Bureau. County Business Patterns 2023. Available at https://api.census.gov/data/2023/cbp (accessed 2026-12-11). ${NOTICE}`,
    url: 'https://api.census.gov/data/2023/cbp',
  },
  extraction: { method: 'api_field', path: null, quote: null, page_ref: null },
  release_date: null, retrieved_at: '2026-12-11T09:30:00Z', snapshot: null, report: null, status: 'active',
}

function Harness() {
  const [factId, setFactId] = useState<string | null>(null)
  return (
    <>
      <button type="button" onClick={() => setFactId('f1')}>Open fact</button>
      <FactDrawer factId={factId} onClose={() => setFactId(null)} />
    </>
  )
}

async function openDrawer(fact: Fact) {
  fetchMock.mockResolvedValue(fact)
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const user = userEvent.setup()
  render(
    <QueryClientProvider client={qc}>
      <Harness />
    </QueryClientProvider>,
  )
  await user.click(screen.getByRole('button', { name: 'Open fact' }))
  return { user, dialog: await screen.findByRole('dialog', { name: fact.label }) }
}

afterEach(cleanup)
beforeEach(() => {
  fetchMock.mockReset()
})

describe('FactDrawer citation', () => {
  it('shows the citation under a labelled heading, with its attribution notice', async () => {
    const { dialog } = await openDrawer(FACT)
    const section = await within(dialog).findByRole('region', { name: 'Citation' })
    expect(within(section).getByText(FACT.citation!.text)).toBeInTheDocument()
    expect(section).toHaveTextContent(NOTICE)
    expect(within(dialog).queryByText(/no citation is available/i)).not.toBeInTheDocument()
  })

  it('does not repeat the attribution row when the citation already contains it', async () => {
    const { dialog } = await openDrawer(FACT)
    await within(dialog).findByRole('region', { name: 'Citation' })
    expect(within(dialog).queryByText('Attribution')).not.toBeInTheDocument()
  })

  it('keeps the attribution row when the citation lacks the source notice', async () => {
    const { dialog } = await openDrawer({ ...FACT, citation: { text: 'U.S. Census Bureau. CBP 2023.', url: '' } })
    await within(dialog).findByRole('region', { name: 'Citation' })
    expect(within(dialog).getByText('Attribution')).toBeInTheDocument()
    expect(within(dialog).getByText(NOTICE)).toBeInTheDocument()
  })

  it('copies the citation text from a labelled button', async () => {
    const { user, dialog } = await openDrawer(FACT)
    await user.click(await within(dialog).findByRole('button', { name: 'Copy citation' }))
    // user-event installs its own clipboard stub in setup(), so read back what was written.
    await waitFor(async () => expect(await navigator.clipboard.readText()).toBe(FACT.citation!.text))
  })

  it.each([
    ['absent', undefined],
    ['null', null],
    ['blank', { text: '   ', url: '' }],
  ])('says so plainly when the citation is %s', async (_name, citation) => {
    const { dialog } = await openDrawer({ ...FACT, citation })
    expect(await within(dialog).findByText(/no citation is available/i)).toBeInTheDocument()
    expect(within(dialog).queryByRole('region', { name: 'Citation' })).not.toBeInTheDocument()
    expect(within(dialog).queryByRole('button', { name: 'Copy citation' })).not.toBeInTheDocument()
  })

  it('keeps Escape and focus return working with the citation shown', async () => {
    const { user } = await openDrawer(FACT)
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    await waitFor(() => expect(screen.getByRole('button', { name: 'Open fact' })).toHaveFocus())
  })
})
