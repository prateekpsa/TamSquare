import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, apiFetch } from '../../src/api/client'
import AssumptionEditor from '../../src/features/estimates/components/AssumptionEditor'
import Narrative from '../../src/features/estimates/components/Narrative'
import ResultCards from '../../src/features/estimates/components/ResultCards'

vi.mock('../../src/api/client', async (orig) => ({
  ...(await orig<typeof import('../../src/api/client')>()),
  apiFetch: vi.fn(),
}))
const fetchMock = vi.mocked(apiFetch)
afterEach(cleanup)

const assumption = {
  id: 'a1', key: 'adoption_rate', label: 'Cloud adoption share', unit: 'percent',
  range: { low: '25.000000', base: '35.000000', high: '50.000000' },
  rationale: 'Vendor survey reports 31% current cloud use.', origin: 'agent', version: 2, supporting_fact_ids: [],
}

const wrap = (ui: ReactNode) => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>)
}

async function openEditor() {
  wrap(<AssumptionEditor estimateId="e1" canEdit />)
  await userEvent.click(await screen.findByRole('button', { name: /edit cloud adoption share/i }))
}

describe('AssumptionEditor', () => {
  beforeEach(() => {
    fetchMock.mockReset()
    fetchMock.mockImplementation(async (_p, o) => {
      if (!o?.method) return [assumption]
      throw new Error('unexpected')
    })
  })

  it('validates ordering, percent bounds and rationale length without calling the API', async () => {
    await openEditor()
    const low = screen.getByLabelText(/^low/i)
    await userEvent.clear(low)
    await userEvent.type(low, '40')
    const high = screen.getByLabelText(/^high/i)
    await userEvent.clear(high)
    await userEvent.type(high, '120')
    const rationale = screen.getByLabelText(/rationale/i)
    await userEvent.clear(rationale)
    await userEvent.type(rationale, 'short')
    await userEvent.click(screen.getByRole('button', { name: /save/i }))
    expect(await screen.findByText(/base must be at least the low value/i)).toBeInTheDocument()
    expect(screen.getByText(/between 0 and 100/i)).toBeInTheDocument()
    expect(screen.getByText(/at least 10 characters/i)).toBeInTheDocument()
    expect(fetchMock.mock.calls.filter(([, o]) => o?.method === 'PATCH')).toHaveLength(0)
  })

  it('after a 412 conflict reloads the server version and keeps what was typed', async () => {
    let served = assumption
    fetchMock.mockImplementation(async (_p, o) => {
      if (o?.method === 'PATCH') {
        // Someone else saved meanwhile: from now on the server holds version 3.
        served = { ...assumption, version: 3, range: { low: '20.000000', base: '33.000000', high: '45.000000' } }
        throw new ApiError(412, 'version_mismatch', 'Version mismatch')
      }
      return [served]
    })
    await openEditor()
    await userEvent.clear(screen.getByLabelText(/^base/i))
    await userEvent.type(screen.getByLabelText(/^base/i), '30')
    await userEvent.click(screen.getByRole('button', { name: /save/i }))
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveTextContent(/changed/i)
    const patch = fetchMock.mock.calls.find(([, o]) => o?.method === 'PATCH')!
    expect(patch[0]).toBe('/estimates/e1/assumptions/a1')
    expect(patch[1]).toMatchObject({ ifMatch: '2', body: { range: { low: '25', base: '30', high: '50' } } })
    // One way forward only: no "Keep editing" that would just conflict again.
    expect(within(dialog).queryByRole('button', { name: /keep editing/i })).not.toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: /review my changes/i }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    // The form is still open with the typed value, and now shows the server's current values.
    expect(screen.getByLabelText(/^base/i)).toHaveValue('30')
    expect(await screen.findByText('Now 33%')).toBeInTheDocument()
    // The next save carries the new version.
    await userEvent.click(screen.getByRole('button', { name: /save/i }))
    await waitFor(() => expect(fetchMock.mock.calls.filter(([, o]) => o?.method === 'PATCH')).toHaveLength(2))
    expect(fetchMock.mock.calls.filter(([, o]) => o?.method === 'PATCH')[1][1]).toMatchObject({ ifMatch: '3' })
  })

  it('shows only exception badges: Edited and a version above 1', async () => {
    fetchMock.mockImplementation(async () => [
      assumption,
      { ...assumption, id: 'a2', label: 'Plain one', version: 1, origin: 'agent' },
      { ...assumption, id: 'a3', label: 'Mine', version: 1, origin: 'user' },
    ])
    wrap(<AssumptionEditor estimateId="e1" canEdit />)
    await screen.findByText('Plain one')
    expect(screen.queryByText(/suggested by agent/i)).not.toBeInTheDocument()
    expect(screen.getAllByText('Edited')).toHaveLength(1)
    expect(screen.getAllByText('v2')).toHaveLength(1)
    expect(screen.queryByText('v1')).not.toBeInTheDocument()
  })

  it('reports unsaved edits to the page and clears the report when the form closes', async () => {
    const onDirtyChange = vi.fn()
    wrap(<AssumptionEditor estimateId="e1" canEdit onDirtyChange={onDirtyChange} />)
    await userEvent.click(await screen.findByRole('button', { name: /edit cloud adoption share/i }))
    await userEvent.type(screen.getByLabelText(/^base/i), '1')
    await waitFor(() => expect(onDirtyChange).toHaveBeenLastCalledWith(true))
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    await userEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Discard changes' }))
    await waitFor(() => expect(onDirtyChange).toHaveBeenLastCalledWith(false))
  })
})

describe('Narrative', () => {
  it('drops script and event handlers and turns data-ref into buttons', async () => {
    const onRef = vi.fn()
    const html =
      '<p onclick="alert(1)">Market is <span data-ref="result:TAM.base">USD 412M</span>' +
      '<script>window.__x = 1</script><img src=x onerror="alert(2)"><a href="javascript:alert(3)">bad</a></p>'
    const { container } = render(<Narrative html={html} onRef={onRef} />)
    expect(container.querySelector('script')).toBeNull()
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('[onclick]')).toBeNull()
    expect(container.querySelector('a')).toBeNull()
    expect(container).not.toHaveTextContent('window.__x')
    await userEvent.click(screen.getByRole('button', { name: 'USD 412M' }))
    expect(onRef).toHaveBeenCalledWith('result:TAM.base')
  })
})

describe('ResultCards', () => {
  it('shows an empty state without results', () => {
    render(<ResultCards results={[]} />)
    expect(screen.getByRole('status')).toHaveTextContent(/no results yet/i)
  })
})
