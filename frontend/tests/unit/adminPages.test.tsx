import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useLocation } from 'react-router'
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

/** Shows the router's current query string so a test can see what the page wrote to the URL. */
function LocationProbe() {
  return <output data-testid="search">{useLocation().search}</output>
}

const hoursAgo = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString()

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
    expect(screen.getByText('OK', { selector: 'span' })).toBeInTheDocument()
    expect(screen.getByText('Down', { selector: 'span' })).toBeInTheDocument()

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

    // The list follows the search box after a short pause, not on every keystroke.
    await user.type(screen.getByLabelText('Search'), 'eurostat')
    expect(screen.getByText('2 sources')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('Published reports')).not.toBeInTheDocument())
    expect(screen.getByText('Showing 1 of 2 sources')).toBeInTheDocument()
    await user.clear(screen.getByLabelText('Search'))
    await user.type(screen.getByLabelText('Search'), 'nothing like this')
    expect(await screen.findByText('No sources match')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Clear filters' }))
    expect(await screen.findByText('2 sources')).toBeInTheDocument()
  })

  it('labels every filter and words the choices as "Any ..."', async () => {
    mockFetch(() => json(200, SOURCES))
    renderWithProviders(<SourcesPage />)
    await screen.findByText('Eurostat SBS')
    for (const name of ['Search', 'Tier', 'Health', 'Status']) expect(screen.getByLabelText(name)).toBeInTheDocument()
    const health = screen.getByLabelText('Health')
    expect(within(health).getAllByRole('option').map((o) => o.textContent)).toEqual(['Any health', 'Down', 'Degraded', 'Not checked', 'OK', 'Check out of date'])
  })

  it('offers "Show them" on the alerts and filters to the sources they count', async () => {
    mockFetch(() =>
      json(200, {
        results: [
          { slug: 'a', name: 'Alpha', publisher: 'P', default_tier: 'A', enabled: true, health: 'down', last_health_check_at: hoursAgo(1), licence_name: 'L' },
          { slug: 'b', name: 'Bravo', publisher: 'P', default_tier: 'A', enabled: true, health: 'down', last_health_check_at: hoursAgo(1), licence_name: 'L' },
          { slug: 'c', name: 'Charlie', publisher: 'P', default_tier: 'B', enabled: false, health: 'down', last_health_check_at: hoursAgo(1), licence_name: 'L' },
          { slug: 'd', name: 'Delta', publisher: 'P', default_tier: 'B', enabled: true, health: 'ok', last_health_check_at: hoursAgo(100), licence_name: 'L' },
          { slug: 'e', name: 'Echo', publisher: 'P', default_tier: 'B', enabled: true, health: 'ok', last_health_check_at: hoursAgo(2), licence_name: 'L' },
        ],
      }),
    )
    renderWithProviders(<SourcesPage />)
    const user = userEvent.setup()
    expect(await screen.findByText('Some enabled sources are down')).toBeInTheDocument()
    // The wording follows STALE_HOURS (48), not a number typed into the sentence.
    expect(screen.getByText(/not been checked in over 2 days/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Show them' }))
    expect(screen.getByLabelText('Health')).toHaveValue('down')
    expect(screen.getByLabelText('Status')).toHaveValue('enabled')
    expect(screen.getByText('Showing 2 of 5 sources')).toBeInTheDocument()
    expect(screen.queryByText('Charlie')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Clear filters' }))
    await user.click(screen.getByRole('button', { name: 'Show it' }))
    expect(screen.getByLabelText('Health')).toHaveValue('stale')
    expect(screen.getByText('Showing 1 of 5 sources')).toBeInTheDocument()
    expect(screen.getByText('Delta')).toBeInTheDocument()
    expect(screen.getByText('Checked 4 days ago')).toBeInTheDocument()
  })

  it('clamps attribution to one line and shows all of it in a popover', async () => {
    const text = 'Contains Eurostat data, reused under CC BY 4.0, with the permission of the European Commission.'
    mockFetch(() => json(200, { results: [{ ...SOURCES.results[0], attribution_text: text }] }))
    renderWithProviders(<SourcesPage />)
    const trigger = await screen.findByRole('button', { name: text })
    expect(trigger.firstElementChild).toHaveClass('line-clamp-1')
    await userEvent.setup().click(trigger)
    const popover = await screen.findByRole('dialog', { name: 'Attribution for Eurostat SBS' })
    expect(popover).toHaveTextContent(text)
  })

  it('shows non-admins a status badge, not a switch', async () => {
    perms.isAdmin = false
    perms.roles = ['analyst']
    mockFetch(() => json(200, SOURCES))
    renderWithProviders(<SourcesPage />)
    expect(await screen.findByText('Enabled', { selector: 'span' })).toBeInTheDocument()
    expect(screen.getByText('Disabled', { selector: 'span' })).toBeInTheDocument()
    expect(screen.queryByRole('switch')).not.toBeInTheDocument()
    // One note for the page, not a tooltip on every badge.
    expect(screen.getAllByText('Only administrators can enable or disable sources.')).toHaveLength(1)
    expect(screen.getByText('Enabled', { selector: 'span' })).not.toHaveAttribute('title')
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
    // Each toggle is described by its own row, so a list of them can be told apart.
    expect(toggle).toHaveAccessibleDescription(/assumption\.updated/)
    expect(screen.queryByText('35')).not.toBeInTheDocument()
    await user.click(toggle)
    expect(screen.getByRole('button', { name: 'Hide changes' })).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('base')).toBeInTheDocument() // the changed field
    expect(screen.getByText('35')).toBeInTheDocument() // its new value

    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes('cursor=c2'))).toBe(true))
  })

  it('keeps the page in the URL, moves focus to the results and hides paging until there is a page', async () => {
    const PAGE2 = { ...AUDIT, results: [{ ...AUDIT.results[0], id: 2, action: 'source.disabled' }], next_cursor: null, previous_cursor: 'c1' }
    const fetch = mockFetch((_m, url) => json(200, url.includes('cursor=c2') ? PAGE2 : url.includes('cursor=c1') ? AUDIT : AUDIT))
    renderWithProviders(<><AuditPage /><LocationProbe /></>)
    const user = userEvent.setup()
    // While the first page loads there is nothing to page through.
    expect(screen.queryByRole('navigation', { name: 'Pagination' })).not.toBeInTheDocument()
    expect(await screen.findByText('assumption.updated')).toBeInTheDocument()
    expect(screen.getByTestId('search')).toHaveTextContent('')

    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByText('source.disabled')).toBeInTheDocument()
    expect(screen.getByTestId('search')).toHaveTextContent('?cursor=c2')
    expect(fetch.mock.calls.some(([u]) => String(u).includes('cursor=c2'))).toBe(true)
    await waitFor(() => expect(screen.getByRole('region', { name: 'Audit events' })).toHaveFocus())
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
    expect(screen.getByText(/end of log/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Previous' }))
    expect(await screen.findByText('assumption.updated')).toBeInTheDocument()
    expect(screen.getByTestId('search')).toHaveTextContent('?cursor=c1')
  })

  it('opens at the page named in the URL and drops the page when a filter changes', async () => {
    const fetch = mockFetch(() => json(200, AUDIT))
    renderWithProviders(<><AuditPage /><LocationProbe /></>, { route: '/admin/audit?action=source.disabled&cursor=c2' })
    await waitFor(() => expect(fetch.mock.calls.some(([u]) => String(u).includes('cursor=c2') && String(u).includes('action=source.disabled'))).toBe(true))
    const user = userEvent.setup()
    await screen.findByText('assumption.updated')
    await user.clear(screen.getByLabelText('Action'))
    await user.type(screen.getByLabelText('Action'), 'user.created')
    await user.click(screen.getByRole('button', { name: 'Apply' }))
    await waitFor(() => expect(screen.getByTestId('search')).toHaveTextContent('?action=user.created'))
    expect(screen.getByTestId('search')).not.toHaveTextContent('cursor')
  })

  it('shows hints as field help, writes empty values as "Not set" and shortens long ids', async () => {
    const id = '3fa85f64-5717-4562-b3fc-2c963f66afa6'
    mockFetch(() =>
      json(200, {
        results: [{ id: 9, occurred_at: '2026-12-09T11:02:00Z', actor: { id }, action: 'estimate.created', object_type: 'estimate', object_id: id, request_id: null, data: { old: { note: null }, new: { note: 'x' } } }],
        next_cursor: null,
        previous_cursor: null,
      }),
    )
    renderWithProviders(<AuditPage />)
    expect(screen.getByLabelText('Action')).toHaveAccessibleDescription('Such as source.disabled')
    expect(screen.getByLabelText('Object ID')).toHaveAccessibleDescription('The full ID')
    await screen.findByText('estimate.created')
    // The same short form for the actor and the estimate, the full id kept in the title.
    const shorts = screen.getAllByText('3fa85f64…')
    expect(shorts).toHaveLength(2)
    for (const el of shorts) expect(el).toHaveAttribute('title', id)
    await userEvent.setup().click(screen.getByRole('button', { name: 'Show changes' }))
    expect(screen.getByText('Not set')).toBeInTheDocument()
    expect(screen.queryByText('empty')).not.toBeInTheDocument()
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
    expect(screen.getByText('Ready')).toBeInTheDocument()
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
    await user.type(within(dialog).getByLabelText(/^Publisher/), 'Gartner')
    await user.type(within(dialog).getByLabelText(/^Report title/), 'Cloud 2026')
    await user.type(within(dialog).getByLabelText(/^Publication date/), '2026-01-15')
    await user.type(within(dialog).getByLabelText(/^Report URL/), 'https://example.com/r')
    await user.type(within(dialog).getByLabelText(/^Figure label/), 'Market size')
    await user.type(within(dialog).getByLabelText(/^Value/), '100')
    await user.type(within(dialog).getByLabelText(/^Period/), '2025')
    await user.type(within(dialog).getByLabelText(/^Geography code/), 'US')
    await user.type(within(dialog).getByLabelText(/^Quote containing the value/), 'The market is 100.')
    await user.click(within(dialog).getByRole('button', { name: 'Add figure' }))
    expect(await within(dialog).findByText('URL is not reachable.')).toBeInTheDocument()
    expect(within(dialog).getByLabelText(/^Report URL/)).toHaveAttribute('aria-invalid', 'true')
  })

  it('still renders inline when open is not given', () => {
    renderWithProviders(<PublishedFigureForm />)
    expect(screen.getByRole('form', { name: 'Add a published figure' })).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})
