import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../src/auth/usePermissions', () => ({
  usePermissions: () => ({ has: () => true, isAdmin: true, roles: ['admin'] }),
}))
vi.mock('../../src/auth/AuthProvider', () => ({
  useAuth: () => ({ user: { id: 'u-admin', email: 'ada@example.com', display_name: 'Ada Admin', roles: ['admin'], permissions: [] } }),
}))
const { default: UsersPage } = await import('../../src/features/admin/pages/UsersPage')
const { json, mockFetch, renderWithProviders } = await import('./helpers')
const { ROLES } = await import('../../src/auth/roles')

afterEach(() => vi.unstubAllGlobals())

const user = (over: Record<string, unknown>) => ({
  role: 'viewer',
  is_active: true,
  last_login: null,
  created_at: '2026-01-05T09:00:00Z',
  ...over,
})
const LIST = {
  results: [
    user({ id: 'u-admin', email: 'ada@example.com', display_name: 'Ada Admin', role: 'admin', last_login: '2026-12-10T09:05:11Z' }),
    user({ id: 'u-bob', email: 'bob@example.com', display_name: 'Bob Analyst', role: 'analyst' }),
  ],
  next_cursor: null,
  previous_cursor: null,
}

const bodyOf = (call: unknown[]) => JSON.parse(String((call[1] as RequestInit).body))
const callsTo = (fetch: ReturnType<typeof mockFetch>, method: string, path: string) =>
  fetch.mock.calls.filter(([u, init]) => (init?.method ?? 'GET') === method && String(u).includes(path))

describe('UsersPage', () => {
  it('lists users with role, status and last sign-in, and defaults to active accounts', async () => {
    const fetch = mockFetch(() => json(200, LIST))
    renderWithProviders(<UsersPage />)
    expect(await screen.findByText('Bob Analyst')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'Users' })).toBeInTheDocument()
    expect(screen.getByText('bob@example.com')).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Role for Bob Analyst' })).toHaveValue('analyst')
    expect(screen.getAllByText('Active')).toHaveLength(2)
    expect(screen.getByText('Never')).toBeInTheDocument()
    expect(screen.getByText('Showing 2 users')).toBeInTheDocument()
    expect(String(fetch.mock.calls[0][0])).toContain('active=true')
    expect(screen.getByRole('button', { name: 'Deactivate Bob Analyst' })).toBeEnabled()
    // The filters have visible labels.
    expect(screen.getByLabelText('Search')).toBeInTheDocument()
    expect(screen.getByLabelText('Role')).toBeInTheDocument()
    expect(screen.getByRole('switch', { name: 'Show deactivated' })).toBeInTheDocument()
  })

  it('shows your own role as text with a visible note, and offers no controls for it', async () => {
    mockFetch(() => json(200, LIST))
    renderWithProviders(<UsersPage />)
    await screen.findByText('Bob Analyst')
    // Not a disabled select with a hidden tooltip: plain text, plus a note a screen reader hears with it.
    expect(screen.queryByRole('combobox', { name: 'Role for Ada Admin' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Ada Admin/ })).not.toBeInTheDocument()
    expect(screen.getByText('(your account)')).toBeVisible()
    const role = screen.getByText('Admin', { selector: 'p' })
    expect(role).toHaveAccessibleDescription(/Another admin can change your role or deactivate you/)
    expect(screen.getByText(/Another admin can change your role/)).toBeVisible()
  })

  it('explains the roles once, in a help popover, not under every row', async () => {
    mockFetch(() => json(200, LIST))
    renderWithProviders(<UsersPage />)
    await screen.findByText('Bob Analyst')
    for (const r of ROLES) expect(screen.queryByText(r.description)).not.toBeInTheDocument()
    expect(screen.queryByText(ROLES[0].summary)).not.toBeInTheDocument()

    const u = userEvent.setup()
    await u.click(screen.getByRole('button', { name: 'What can each role do?' }))
    const help = await screen.findByRole('dialog', { name: 'What each role can do' })
    expect(within(help).getAllByRole('term').map((t) => t.textContent)).toEqual(['Viewer', 'Analyst', 'Admin'])
    expect(within(help).getAllByRole('definition').map((d) => d.textContent)).toEqual(ROLES.map((r) => r.summary))
    await u.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(screen.getByRole('button', { name: 'What can each role do?' })).toHaveFocus()
  })

  it('asks before changing a role and saves nothing until it is confirmed', async () => {
    const fetch = mockFetch(() => json(200, LIST))
    renderWithProviders(<UsersPage />)
    const u = userEvent.setup()
    const select = await screen.findByRole('combobox', { name: 'Role for Bob Analyst' })

    await u.selectOptions(select, 'admin')
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog).toHaveTextContent('Make Bob Analyst an Admin?')
    expect(dialog).toHaveTextContent(ROLES[2].description)
    expect(callsTo(fetch, 'PATCH', '/users/')).toHaveLength(0)
    // The select still shows the saved role while the question is open.
    expect(select).toHaveValue('analyst')

    // Cancel: nothing saved, the role is unchanged, and focus is back on the select.
    await u.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument())
    expect(callsTo(fetch, 'PATCH', '/users/')).toHaveLength(0)
    expect(select).toHaveValue('analyst')
    expect(select).toHaveFocus()

    await u.selectOptions(select, 'viewer')
    const second = await screen.findByRole('alertdialog')
    expect(second).toHaveTextContent('Make Bob Analyst a Viewer?')
    await u.click(within(second).getByRole('button', { name: 'Change role' }))
    await waitFor(() => expect(callsTo(fetch, 'PATCH', '/users/u-bob')).toHaveLength(1))
    expect(bodyOf(callsTo(fetch, 'PATCH', '/users/u-bob')[0])).toEqual({ role: 'viewer' })
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument())
  })

  it('shows a fixed-size saving indicator on the row that is saving', async () => {
    mockFetch((method) => (method === 'PATCH' ? new Promise<Response>(() => {}) : json(200, LIST)))
    renderWithProviders(<UsersPage />)
    const u = userEvent.setup()
    await u.selectOptions(await screen.findByRole('combobox', { name: 'Role for Bob Analyst' }), 'admin')
    await u.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Change role' }))
    expect(await screen.findByText('Saving Bob Analyst…')).toBeInTheDocument()
    // Escape does not close the question while the request runs.
    await u.keyboard('{Escape}')
    expect(screen.getByRole('alertdialog')).toBeInTheDocument()
  })

  it('creates a user with the entered details', async () => {
    const fetch = mockFetch((method) =>
      method === 'POST'
        ? json(201, user({ id: 'u-new', email: 'cy@example.com', display_name: 'Cy Viewer' }))
        : json(200, LIST),
    )
    renderWithProviders(<UsersPage />)
    const u = userEvent.setup()
    await u.click(await screen.findByRole('button', { name: 'New user' }))
    const dialog = await screen.findByRole('dialog')
    await waitFor(() => expect(within(dialog).getByLabelText(/^Email/)).toHaveFocus())

    await u.click(within(dialog).getByRole('button', { name: 'Create user' }))
    expect(await within(dialog).findByText('Enter an email address.')).toBeInTheDocument()
    expect(callsTo(fetch, 'POST', '/users')).toHaveLength(0)

    await u.type(within(dialog).getByLabelText(/^Email/), 'cy@example.com')
    await u.type(within(dialog).getByLabelText(/^Display name/), 'Cy Viewer')
    await u.type(within(dialog).getByLabelText(/^Initial password/), 'short')
    await u.click(within(dialog).getByRole('button', { name: 'Create user' }))
    expect(await within(dialog).findByText('Use at least 12 characters.')).toBeInTheDocument()

    await u.clear(within(dialog).getByLabelText(/^Initial password/))
    await u.type(within(dialog).getByLabelText(/^Initial password/), 'correct horse battery')
    await u.click(within(dialog).getByRole('button', { name: 'Create user' }))

    await waitFor(() => expect(callsTo(fetch, 'POST', '/users')).toHaveLength(1))
    expect(bodyOf(callsTo(fetch, 'POST', '/users')[0])).toEqual({
      email: 'cy@example.com',
      display_name: 'Cy Viewer',
      role: 'viewer',
      password: 'correct horse battery',
    })
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('puts a duplicate-email 409 on the email field', async () => {
    mockFetch((method) =>
      method === 'POST' ? json(409, { error: { code: 'duplicate', message: 'Duplicate.' } }) : json(200, LIST),
    )
    renderWithProviders(<UsersPage />)
    const u = userEvent.setup()
    await u.click(await screen.findByRole('button', { name: 'New user' }))
    const dialog = await screen.findByRole('dialog')
    await u.type(within(dialog).getByLabelText(/^Email/), 'bob@example.com')
    await u.type(within(dialog).getByLabelText(/^Display name/), 'Bob Again')
    await u.type(within(dialog).getByLabelText(/^Initial password/), 'correct horse battery')
    await u.click(within(dialog).getByRole('button', { name: 'Create user' }))
    expect(await within(dialog).findByText('A user with this email already exists.')).toBeInTheDocument()
    expect(within(dialog).getByLabelText(/^Email/)).toBeInvalid()
  })

  it('shows the server message when a deactivation is refused (409 invalid_state)', async () => {
    const message = 'You cannot deactivate yourself.'
    const fetch = mockFetch((method) =>
      method === 'PATCH' ? json(409, { error: { code: 'invalid_state', message } }) : json(200, LIST),
    )
    renderWithProviders(<UsersPage />)
    const u = userEvent.setup()
    await u.click(await screen.findByRole('button', { name: 'Deactivate Bob Analyst' }))
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog).toHaveTextContent('Deactivate Bob Analyst?')
    expect(dialog).toHaveTextContent('signs them out everywhere')
    expect(dialog).toHaveTextContent('estimates are kept')
    expect(callsTo(fetch, 'PATCH', '/users/')).toHaveLength(0)
    await u.click(within(dialog).getByRole('button', { name: 'Deactivate' }))

    await waitFor(() => expect(callsTo(fetch, 'PATCH', '/users/u-bob')).toHaveLength(1))
    expect(bodyOf(callsTo(fetch, 'PATCH', '/users/u-bob')[0])).toEqual({ is_active: false })
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(message)
    expect(alert).toHaveTextContent('Bob Analyst')
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
  })

  it('moves focus to the next row when a deactivated user leaves the list', async () => {
    let list = {
      ...LIST,
      results: [...LIST.results, user({ id: 'u-cy', email: 'cy@example.com', display_name: 'Cy Viewer' })],
    }
    mockFetch((method) => {
      if (method === 'PATCH') {
        list = { ...list, results: list.results.filter((r) => r.id !== 'u-bob') }
        return json(200, {})
      }
      return json(200, list)
    })
    renderWithProviders(<UsersPage />)
    const u = userEvent.setup()
    await u.click(await screen.findByRole('button', { name: 'Deactivate Bob Analyst' }))
    await u.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Deactivate' }))
    await waitFor(() => expect(screen.queryByText('Bob Analyst')).not.toBeInTheDocument())
    expect(screen.getByRole('button', { name: 'Deactivate Cy Viewer' })).toHaveFocus()
  })

  it('falls back to the results line when no other row has an action', async () => {
    let list = { ...LIST }
    mockFetch((method) => {
      if (method === 'PATCH') {
        list = { ...list, results: list.results.filter((r) => r.id !== 'u-bob') }
        return json(200, {})
      }
      return json(200, list)
    })
    renderWithProviders(<UsersPage />)
    const u = userEvent.setup()
    await u.click(await screen.findByRole('button', { name: 'Deactivate Bob Analyst' }))
    await u.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Deactivate' }))
    await waitFor(() => expect(screen.queryByText('Bob Analyst')).not.toBeInTheDocument())
    expect(screen.getByText('Showing 1 user')).toHaveFocus()
  })

  it('keeps the new-user dialog open while the account is being created', async () => {
    const fetch = mockFetch((method) => (method === 'POST' ? new Promise<Response>(() => {}) : json(200, LIST)))
    renderWithProviders(<UsersPage />)
    const u = userEvent.setup()
    await u.click(await screen.findByRole('button', { name: 'New user' }))
    const dialog = await screen.findByRole('dialog')
    await u.type(within(dialog).getByLabelText(/^Email/), 'cy@example.com')
    await u.type(within(dialog).getByLabelText(/^Display name/), 'Cy Viewer')
    await u.type(within(dialog).getByLabelText(/^Initial password/), 'correct horse battery')
    await u.click(within(dialog).getByRole('button', { name: 'Create user' }))
    await waitFor(() => expect(callsTo(fetch, 'POST', '/users')).toHaveLength(1))

    await u.keyboard('{Escape}')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Close' })).toBeDisabled()
    expect(within(dialog).getByRole('button', { name: 'Cancel' })).toBeDisabled()
    // The role hint is the full description; nothing repeats the password hint.
    expect(within(dialog).getByText(ROLES[0].description)).toBeInTheDocument()
    expect(within(dialog).getAllByText(/Share the password with them securely/)).toHaveLength(1)
  })

  it('returns focus to the New user button after creating the first user from the empty state', async () => {
    let list = { results: [] as unknown[], next_cursor: null, previous_cursor: null }
    mockFetch((method) => {
      if (method === 'POST') {
        list = { ...list, results: [user({ id: 'u-cy', email: 'cy@example.com', display_name: 'Cy Viewer' })] }
        return json(201, list.results[0])
      }
      return json(200, list)
    })
    renderWithProviders(<UsersPage />)
    const u = userEvent.setup()
    await screen.findByText('No users yet')
    const [header, emptyState] = screen.getAllByRole('button', { name: 'New user' })
    await u.click(emptyState)
    const dialog = await screen.findByRole('dialog')
    await u.type(within(dialog).getByLabelText(/^Email/), 'cy@example.com')
    await u.type(within(dialog).getByLabelText(/^Display name/), 'Cy Viewer')
    await u.type(within(dialog).getByLabelText(/^Initial password/), 'correct horse battery')
    await u.click(within(dialog).getByRole('button', { name: 'Create user' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    await screen.findByText('Cy Viewer')
    expect(screen.queryByText('No users yet')).not.toBeInTheDocument()
    expect(header).toHaveFocus()
  })

  it('shows the count as loaded while more pages remain', async () => {
    mockFetch(() => json(200, { ...LIST, next_cursor: 'c2' }))
    renderWithProviders(<UsersPage />)
    expect(await screen.findByText('2 loaded')).toBeInTheDocument()
    expect(screen.queryByText(/so far/)).not.toBeInTheDocument()
  })
})
