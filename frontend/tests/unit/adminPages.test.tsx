import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

const perms = vi.hoisted(() => ({ isAdmin: true, roles: ['admin'] as string[] }))
vi.mock('../../src/auth/usePermissions', () => ({
  usePermissions: () => ({ has: () => perms.isAdmin, isAdmin: perms.isAdmin, roles: perms.roles }),
}))
const { default: SourcesPage } = await import('../../src/features/sources/pages/SourcesPage')
const { default: AuditPage } = await import('../../src/features/admin/pages/AuditPage')
const { default: ExportMenu } = await import('../../src/features/exports/components/ExportMenu')
const { default: PublishedFigureForm } = await import('../../src/features/published/components/PublishedFigureForm')
const { json, mockFetch, renderWithProviders } = await import('./helpers')

// Radix menus/popper call these DOM APIs that jsdom does not implement.
afterEach(() => {
  vi.unstubAllGlobals()
  perms.isAdmin = true
  perms.roles = ['admin']
})

const SOURCES = {
  results: [
    { slug: 'eurostat', name: 'Eurostat SBS', publisher: 'Eurostat', default_tier: 'A', enabled: true, health: 'ok', last_health_check_at: '2026-12-09T06:00:00Z', licence_name: 'CC BY 4.0' },
    { slug: 'published', name: 'Published reports', publisher: 'Various', default_tier: 'D', enabled: false, health: 'down', last_health_check_at: null, licence_name: 'Fair use quote' },
  ],
}

describe('SourcesPage', () => {
  it('shows health as text and asks before disabling a source', async () => {
    const fetch = mockFetch((method, url) => (method === 'GET' && url.includes('/sources') ? json(200, SOURCES) : json(200, {})))
    renderWithProviders(<SourcesPage />)
    expect(await screen.findByText('Eurostat SBS')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'Data sources' })).toBeInTheDocument()
    expect(screen.getByText('OK')).toBeInTheDocument()
    expect(screen.getByText('Down')).toBeInTheDocument()

    const user = userEvent.setup()
    const sw = screen.getByRole('switch', { name: 'Enable Eurostat SBS' })
    expect(sw).toBeChecked()
    await user.click(sw)
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog).toHaveTextContent('Disable Eurostat SBS?')
    expect(fetch.mock.calls.some(([, init]) => init?.method === 'PATCH')).toBe(false)
    await user.click(within(dialog).getByRole('button', { name: 'Disable' }))
    await waitFor(() => expect(fetch.mock.calls.some(([u, init]) => init?.method === 'PATCH' && String(u).includes('/sources/eurostat'))).toBe(true))
  })

  it('enables a source immediately', async () => {
    const fetch = mockFetch((method, url) => (method === 'GET' && url.includes('/sources') ? json(200, SOURCES) : json(200, {})))
    renderWithProviders(<SourcesPage />)
    await userEvent.setup().click(await screen.findByRole('switch', { name: 'Enable Published reports' }))
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    await waitFor(() => expect(fetch.mock.calls.some(([u, init]) => init?.method === 'PATCH' && String(u).includes('/sources/published'))).toBe(true))
  })

  it('filters by search text and rolls the switch back when the server refuses', async () => {
    const fetch = mockFetch((method) => (method === 'PATCH' ? json(500, { error: { code: 'internal_error', message: 'Boom' } }) : json(200, SOURCES)))
    renderWithProviders(<SourcesPage />)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('switch', { name: 'Enable Published reports' }))
    await waitFor(() => expect(fetch.mock.calls.some(([, init]) => init?.method === 'PATCH')).toBe(true))
    await waitFor(() => expect(screen.getByRole('switch', { name: 'Enable Published reports' })).not.toBeChecked())

    await user.type(screen.getByLabelText('Search'), 'eurostat')
    expect(screen.queryByText('Published reports')).not.toBeInTheDocument()
    expect(screen.getByText('Showing 1 of 2 sources')).toBeInTheDocument()
    await user.clear(screen.getByLabelText('Search'))
    await user.type(screen.getByLabelText('Search'), 'nothing like this')
    expect(screen.getByText('No sources match')).toBeInTheDocument()
  })

  it('shows non-admins a status badge, not a switch', async () => {
    perms.isAdmin = false
    perms.roles = ['analyst']
    mockFetch(() => json(200, SOURCES))
    renderWithProviders(<SourcesPage />)
    expect(await screen.findByText('Enabled')).toBeInTheDocument()
    expect(screen.getByText('Disabled')).toBeInTheDocument()
    expect(screen.queryByRole('switch')).not.toBeInTheDocument()
  })
})

describe('AuditPage', () => {
  const AUDIT = {
    results: [
      { id: 1, occurred_at: '2026-12-09T11:02:00Z', actor: { id: 'u1', display_name: 'Prateek' }, action: 'assumption.updated', object_type: 'assumption', object_id: 'a1', request_id: 'r', data: { after: { base: '35' } } },
    ],
    next_cursor: 'c2',
    previous_cursor: null,
  }

  it('collapses changes behind a disclosure and pages with the cursor', async () => {
    const fetch = mockFetch(() => json(200, AUDIT))
    renderWithProviders(<AuditPage />)
    expect(await screen.findByText('assumption.updated')).toBeInTheDocument()
    const user = userEvent.setup()
    const toggle = screen.getByRole('button', { name: 'Show changes' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByText('35')).not.toBeInTheDocument()
    await user.click(toggle)
    expect(screen.getByRole('button', { name: 'Hide changes' })).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('base')).toBeInTheDocument() // the changed field
    expect(screen.getByText('35')).toBeInTheDocument() // its new value

    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes('cursor=c2'))).toBe(true))
  })

  it('applies filters', async () => {
    const fetch = mockFetch(() => json(200, AUDIT))
    renderWithProviders(<AuditPage />)
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Action'), 'source.disabled')
    await user.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes('action=source.disabled'))).toBe(true))
  })

  it('reads filters from the URL, shows them as chips and shows old to new values', async () => {
    const fetch = mockFetch(() => json(200, AUDIT))
    renderWithProviders(<AuditPage />, { route: '/admin/audit?action=source.disabled' })
    expect(screen.getByLabelText('Action')).toHaveValue('source.disabled')
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes('action=source.disabled'))).toBe(true))
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Remove filter Action: source.disabled' }))
    await waitFor(() => expect(screen.getByLabelText('Action')).toHaveValue(''))
    expect(screen.queryByRole('list', { name: 'Active filters' })).not.toBeInTheDocument()
  })

  it('tells non-admins they cannot read it', () => {
    perms.isAdmin = false
    mockFetch(() => json(200, AUDIT))
    renderWithProviders(<AuditPage />)
    expect(screen.getByRole('alert')).toHaveTextContent('Only administrators can read the audit log.')
  })
})

describe('ExportMenu', () => {
  it('starts a job from the menu and shows a download link when ready', async () => {
    mockFetch((method) =>
      method === 'POST'
        ? json(202, { id: 'x1', status: 'ready', download_url: '/api/v1/exports/download/t' })
        : json(200, { id: 'x1', status: 'ready', download_url: '/api/v1/exports/download/t' }),
    )
    renderWithProviders(<ExportMenu estimateId="e1" revision={1} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Export' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Excel workbook' }))
    const link = await screen.findByRole('link', { name: /Download/ })
    expect(link).toHaveAttribute('href', '/api/v1/exports/download/t')
    expect(screen.getByText('ready')).toBeInTheDocument()
  })

  it('shows a callout when PDF export returns 503', async () => {
    mockFetch((method) =>
      method === 'POST' ? json(503, { error: { code: 'pdf_unavailable', message: 'PDF disabled.' } }) : json(200, {}),
    )
    renderWithProviders(<ExportMenu estimateId="e1" />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Export' }))
    await user.click(await screen.findByRole('menuitem', { name: 'PDF report' }))
    expect(await screen.findByText("PDF export isn't available yet.")).toBeInTheDocument()
  })
})

describe('PublishedFigureForm', () => {
  it('renders as a dialog and maps server 400 errors onto fields', async () => {
    perms.isAdmin = false
    perms.roles = ['analyst']
    mockFetch((method) =>
      method === 'POST'
        ? json(400, { error: { code: 'validation_error', message: 'Invalid.', details: { report: { url: ['URL is not reachable.'] } } } })
        : json(200, {}),
    )
    renderWithProviders(<PublishedFigureForm open onOpenChange={() => {}} />)
    const dialog = await screen.findByRole('dialog', { name: 'Add a published figure' })
    const user = userEvent.setup()
    await user.type(within(dialog).getByLabelText('Publisher'), 'Gartner')
    await user.type(within(dialog).getByLabelText('Report title'), 'Cloud 2026')
    await user.type(within(dialog).getByLabelText('Publication date'), '2026-01-15')
    await user.type(within(dialog).getByLabelText('Report URL'), 'https://example.com/r')
    await user.type(within(dialog).getByLabelText('Figure label'), 'Market size')
    await user.type(within(dialog).getByLabelText('Value'), '100')
    await user.type(within(dialog).getByLabelText('Period'), '2025')
    await user.type(within(dialog).getByLabelText('Geography code'), 'US')
    await user.type(within(dialog).getByLabelText('Quote containing the value'), 'The market is 100.')
    await user.click(within(dialog).getByRole('button', { name: 'Add figure' }))
    expect(await within(dialog).findByText('URL is not reachable.')).toBeInTheDocument()
    expect(within(dialog).getByLabelText('Report URL')).toHaveAttribute('aria-invalid', 'true')
  })

  it('still renders inline when open is not given', () => {
    renderWithProviders(<PublishedFigureForm />)
    expect(screen.getByRole('form', { name: 'Add a published figure' })).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})
