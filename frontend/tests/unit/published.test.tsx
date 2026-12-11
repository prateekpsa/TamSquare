import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Estimate, EstimateResult } from '../../src/api/types'
import PublishedComparison from '../../src/features/estimates/components/PublishedComparison'
import PublishedFigureForm from '../../src/features/published/components/PublishedFigureForm'
import { json, mockFetch } from './helpers'

const perms = vi.hoisted(() => ({ roles: ['analyst'] as string[], isAdmin: false }))
vi.mock('../../src/auth/usePermissions', () => ({
  usePermissions: () => ({ has: () => true, isAdmin: perms.isAdmin, roles: perms.roles }),
}))
vi.mock('sonner', async (orig) => ({
  ...(await orig<typeof import('sonner')>()),
  toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), info: vi.fn() }),
}))

afterEach(() => {
  cleanup()
  perms.roles = ['analyst']
  perms.isAdmin = false
})

const TAM: EstimateResult = { measure: 'TAM', range: { low: '90', base: '100', high: '110' }, currency: 'USD', grade: 'B' }
type Comparison = NonNullable<Estimate['published_comparisons']>[number]
const row = (over: Partial<Comparison> = {}): Comparison => ({
  fact_id: 'f1', publisher: 'Analyst Co', title: 'SaaS report', value: '108', currency: 'USD', tier: 'C', scope_match: 'full', ...over,
})

function wrap(ui: React.ReactElement, qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
  return qc
}

describe('PublishedComparison', () => {
  it('shows each figure with its difference from our TAM once, a sentence-case tier D badge and a readable scope', () => {
    wrap(
      <PublishedComparison
        estimateId="e1"
        tam={TAM}
        onOpenFact={() => {}}
        comparisons={[row(), row({ fact_id: 'f2', title: 'Other report', value: '80', tier: 'D', scope_match: 'partial' }), row({ fact_id: 'f3', title: 'Odd', scope_match: 'none' })]}
      />,
    )
    expect(screen.getAllByText('+8% vs our TAM')).toHaveLength(2) // f1 and f3 (both 108)
    expect(screen.getByText('−20% vs our TAM')).toBeInTheDocument()
    expect(screen.getByText('Cross-check only')).toBeInTheDocument()
    expect(screen.queryByText('cross-check only')).not.toBeInTheDocument()
    expect(screen.getByText('Same scope')).toBeInTheDocument()
    expect(screen.getByText('Partly the same scope')).toBeInTheDocument()
    expect(screen.getByText('Different scope')).toBeInTheDocument()
    expect(screen.queryByText('partial')).not.toBeInTheDocument()
  })

  it('renders a figure whose scope, publisher and title are null (as the API sends them)', () => {
    wrap(
      <PublishedComparison
        estimateId="e1"
        tam={TAM}
        onOpenFact={() => {}}
        comparisons={[row({ scope_match: null }), row({ fact_id: 'f2', publisher: null, title: null, scope_match: null })]}
      />,
    )
    expect(screen.getAllByText('Not assessed')).toHaveLength(2)
    expect(screen.getByRole('button', { name: 'Published figure' })).toBeInTheDocument()
  })

  it('opens the fact from a row', async () => {
    const onOpenFact = vi.fn()
    wrap(<PublishedComparison estimateId="e1" tam={TAM} onOpenFact={onOpenFact} comparisons={[row()]} />)
    await userEvent.click(screen.getByRole('button', { name: 'Analyst Co: SaaS report' }))
    expect(onOpenFact).toHaveBeenCalledWith('f1')
  })

  it('shows an empty state, and keeps the add button for analysts', () => {
    wrap(<PublishedComparison estimateId="e1" tam={TAM} onOpenFact={() => {}} comparisons={[]} />)
    expect(screen.getByText('No published figures yet')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add a published figure' })).toBeInTheDocument()
  })

  it('hides the add button from viewers', () => {
    perms.roles = ['viewer']
    wrap(<PublishedComparison estimateId="e1" tam={TAM} onOpenFact={() => {}} comparisons={null} />)
    expect(screen.getByText('No published figures yet')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add a published figure' })).not.toBeInTheDocument()
  })
})

async function fill(dialog: HTMLElement) {
  const user = userEvent.setup()
  await user.type(within(dialog).getByLabelText(/^Publisher/), 'Gartner')
  await user.type(within(dialog).getByLabelText(/^Report title/), 'Cloud 2026')
  await user.type(within(dialog).getByLabelText(/^Publication date/), '2026-01-15')
  await user.type(within(dialog).getByLabelText(/^Report URL/), 'https://example.com/r')
  await user.type(within(dialog).getByLabelText(/^Figure label/), 'Market size')
  await user.type(within(dialog).getByLabelText(/^Value/), '100')
  await user.type(within(dialog).getByLabelText(/^Period/), '2025')
  await user.type(within(dialog).getByLabelText(/^Geography code/), 'US')
  await user.type(within(dialog).getByLabelText(/^Quote containing the value/), 'The market is 100.')
  return user
}

describe('PublishedFigureForm', () => {
  it('refreshes the estimate when a figure is saved, then closes', async () => {
    mockFetch(() => json(201, { id: 'f9' }))
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const invalidate = vi.spyOn(qc, 'invalidateQueries')
    const onOpenChange = vi.fn()
    wrap(<PublishedFigureForm estimateId="e1" open onOpenChange={onOpenChange} />, qc)
    const dialog = await screen.findByRole('dialog', { name: 'Add a published figure' })
    const user = await fill(dialog)
    // The submit button sits in the pinned footer, outside the <form>, and still submits it.
    const submit = within(dialog).getByRole('button', { name: 'Add figure' })
    expect(submit.closest('form')).toBeNull()
    await user.click(submit)
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ['estimate', 'e1'] }))
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
  })

  it('writes validation messages as full sentences and shows them inline only', async () => {
    mockFetch(() => json(200, {}))
    const { toast } = await import('sonner')
    wrap(<PublishedFigureForm open onOpenChange={() => {}} />)
    const dialog = await screen.findByRole('dialog', { name: 'Add a published figure' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add figure' }))
    expect(await within(dialog).findByText('Enter the publisher.')).toBeInTheDocument()
    expect(within(dialog).getByText('Enter the report title.')).toBeInTheDocument()
    expect(within(dialog).getByText('Enter the quote that states the figure.')).toBeInTheDocument()
    expect(within(dialog).queryByText('Required')).not.toBeInTheDocument()
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('marks required fields and shows a server field error inline without a toast', async () => {
    mockFetch(() => json(400, { error: { code: 'validation_error', message: 'Invalid.', details: { report: { url: ['URL is not reachable.'] } } } }))
    const { toast } = await import('sonner')
    wrap(<PublishedFigureForm open onOpenChange={() => {}} />)
    const dialog = await screen.findByRole('dialog', { name: 'Add a published figure' })
    expect(within(dialog).getByLabelText(/^Publisher/)).toBeRequired()
    expect(within(dialog).getByLabelText(/^Page reference/)).not.toBeRequired()
    const user = await fill(dialog)
    await user.click(within(dialog).getByRole('button', { name: 'Add figure' }))
    expect(await within(dialog).findByText('URL is not reachable.')).toBeInTheDocument()
    expect(toast.error).not.toHaveBeenCalled()
  })

  it('cannot be closed while the request is running', async () => {
    let release!: () => void
    mockFetch((method, url) =>
      method === 'POST' && url.endsWith('/published-figures')
        ? new Promise<Response>((res) => { release = () => res(json(201, { id: 'f9' })) })
        : json(200, {}),
    )
    const onOpenChange = vi.fn()
    wrap(<PublishedFigureForm open onOpenChange={onOpenChange} />)
    const dialog = await screen.findByRole('dialog', { name: 'Add a published figure' })
    const user = await fill(dialog)
    await user.click(within(dialog).getByRole('button', { name: 'Add figure' }))
    await waitFor(() => expect(within(dialog).getByRole('button', { name: 'Close' })).toBeDisabled())
    await user.keyboard('{Escape}')
    expect(onOpenChange).not.toHaveBeenCalled()
    release()
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
  })
})
