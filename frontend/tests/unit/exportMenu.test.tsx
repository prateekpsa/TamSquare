import { cleanup, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ExportMenu from '../../src/features/exports/components/ExportMenu'
import { json, mockFetch, renderWithProviders } from './helpers'

vi.mock('sonner', async (orig) => ({
  ...(await orig<typeof import('sonner')>()),
  toast: Object.assign(vi.fn(), { success: vi.fn(), error: vi.fn(), info: vi.fn() }),
}))

afterEach(cleanup)

const READY = (id: string) => ({ id, status: 'ready', download_url: `/api/v1/exports/download/${id}`, byte_size: 2048 })

async function start(user: ReturnType<typeof userEvent.setup>, format: string) {
  await user.click(screen.getByRole('button', { name: 'Export' }))
  await user.click(await screen.findByRole('menuitem', { name: format }))
}

describe('ExportMenu', () => {
  it('opens the job panel when an export starts, with a download link and one announcement', async () => {
    mockFetch(() => json(200, READY('x1')))
    renderWithProviders(<ExportMenu estimateId="e1" revision={1} />)
    const user = userEvent.setup()
    await start(user, 'Excel workbook')

    const list = await screen.findByRole('list', { name: 'Export jobs' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(1)
    expect(within(list).getByText('Ready')).toBeInTheDocument()
    expect(within(list).getByRole('link', { name: /Download Excel workbook/ })).toHaveAttribute('href', '/api/v1/exports/download/x1')
    // The panel is not a live region; one status line says what happened.
    expect(list).not.toHaveAttribute('aria-live')
    expect(screen.getAllByRole('status')).toHaveLength(1)
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Excel workbook is ready to download.'))
    // The button that opens the panel says how many are ready.
    expect(screen.getByRole('button', { name: /Downloads, 1 ready/ })).toBeInTheDocument()
  })

  it('replaces the row of a format when it is tried again, instead of adding a second one', async () => {
    let posts = 0
    mockFetch((method, url) => {
      if (method === 'POST') return json(200, posts++ === 0 ? { id: 'x1', status: 'failed' } : { id: 'x2', status: 'ready', download_url: '/api/v1/exports/download/x2' })
      return json(200, url.endsWith('/exports/x1') ? { id: 'x1', status: 'failed' } : READY('x2'))
    })
    renderWithProviders(<ExportMenu estimateId="e1" />)
    const user = userEvent.setup()
    await start(user, 'Excel workbook')

    const list = await screen.findByRole('list', { name: 'Export jobs' })
    expect(within(list).getByText('Failed')).toBeInTheDocument()
    await user.click(within(list).getByRole('button', { name: /Try again/ }))

    await waitFor(() => expect(within(screen.getByRole('list', { name: 'Export jobs' })).getByText('Ready')).toBeInTheDocument())
    const after = screen.getByRole('list', { name: 'Export jobs' })
    expect(within(after).getAllByRole('listitem')).toHaveLength(1)
    expect(within(after).queryByText('Failed')).not.toBeInTheDocument()
    expect(posts).toBe(2)
  })

  it('keeps one row per format and lets a finished row be dismissed', async () => {
    let n = 0
    mockFetch(() => json(200, READY(`x${++n}`)))
    renderWithProviders(<ExportMenu estimateId="e1" />)
    const user = userEvent.setup()
    await start(user, 'Excel workbook')
    await screen.findByRole('list', { name: 'Export jobs' })
    await user.keyboard('{Escape}')
    await start(user, 'Provenance JSON')

    const list = await screen.findByRole('list', { name: 'Export jobs' })
    await waitFor(() => expect(within(list).getAllByRole('listitem')).toHaveLength(2))

    await user.click(within(list).getByRole('button', { name: 'Dismiss Excel workbook' }))
    expect(within(screen.getByRole('list', { name: 'Export jobs' })).getAllByRole('listitem')).toHaveLength(1)
    expect(screen.queryByText('Excel workbook')).not.toBeInTheDocument()
  })

  it('does not offer to dismiss a job that is still being prepared', async () => {
    mockFetch(() => json(200, { id: 'x1', status: 'running' }))
    renderWithProviders(<ExportMenu estimateId="e1" />)
    const user = userEvent.setup()
    await start(user, 'PDF report')
    const list = await screen.findByRole('list', { name: 'Export jobs' })
    expect(within(list).getByText('Preparing')).toBeInTheDocument()
    expect(within(list).queryByRole('button', { name: /Dismiss/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Downloads \(preparing\)/ })).toBeInTheDocument()
  })

  it('says PDF export is not available when the server answers 503, and disables the item', async () => {
    mockFetch(() => json(503, { error: { code: 'pdf_unavailable', message: 'PDF disabled.' } }))
    renderWithProviders(<ExportMenu estimateId="e1" />)
    const user = userEvent.setup()
    await start(user, 'PDF report')
    expect(await screen.findByText("PDF export isn't available yet.")).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Export jobs' })).not.toBeInTheDocument()
    // Focus is back on the Export button, not lost.
    await waitFor(() => expect(screen.getByRole('button', { name: 'Export' })).toHaveFocus())
    await user.click(screen.getByRole('button', { name: 'Export' }))
    expect(await screen.findByRole('menuitem', { name: /PDF report/ })).toHaveAttribute('aria-disabled', 'true')
  })
})
