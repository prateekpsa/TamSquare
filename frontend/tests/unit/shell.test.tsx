import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, MemoryRouter, Route, RouterProvider, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AuthState } from '../../src/auth/AuthProvider'

const auth: { current: Partial<AuthState> } = { current: {} }
vi.mock('../../src/auth/AuthProvider', () => ({ useAuth: () => auth.current }))
const { AppShell } = await import('../../src/components/layout/AppShell')
const { PageHeader } = await import('../../src/components/layout/PageHeader')
const { default: NotFoundPage } = await import('../../src/app/NotFoundPage')
const { default: ErrorPage } = await import('../../src/app/ErrorPage')

// Radix menus/popper call these DOM APIs that jsdom does not implement.
const KEY = 'tamsquare.sidebar.collapsed'

const signOut = vi.fn(async () => {})

function setUser(roles: string[] = ['analyst'], permissions: string[] = []) {
  auth.current = {
    user: { id: '1', email: 'alice@example.com', display_name: 'Alice Example', roles, permissions },
    loading: false,
    signOut,
  }
}

function renderShell(path = '/') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/login" element={<p>Login page</p>} />
        <Route element={<AppShell />}>
          <Route path="*" element={<p>Child page</p>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  )
}

const sidebar = () => screen.getByRole('navigation', { name: 'Main' })

beforeEach(() => {
  localStorage.clear()
  signOut.mockClear()
  setUser()
})

afterEach(() => {
  localStorage.clear()
})

describe('AppShell landmarks', () => {
  it('renders one main landmark with a skip link targeting it', () => {
    renderShell()
    const mains = screen.getAllByRole('main')
    expect(mains).toHaveLength(1)
    expect(mains[0]).toHaveAttribute('id', 'main')
    expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#main')
    expect(within(mains[0]!).getByText('Child page')).toBeInTheDocument()
  })
})

describe('Main navigation', () => {
  it('shows an analyst without permissions only Estimates and Sources', () => {
    renderShell()
    const nav = sidebar()
    expect(within(nav).getByRole('link', { name: 'Estimates' })).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Sources' })).toBeInTheDocument()
    expect(within(nav).queryByRole('link', { name: 'New estimate' })).not.toBeInTheDocument()
    expect(within(nav).queryByRole('link', { name: 'Audit' })).not.toBeInTheDocument()
    expect(within(nav).queryByText('Admin')).not.toBeInTheDocument()
  })

  it('shows New estimate with estimate.create', () => {
    setUser(['analyst'], ['estimate.create'])
    renderShell()
    expect(within(sidebar()).getByRole('link', { name: 'New estimate' })).toHaveAttribute('href', '/estimates/new')
    expect(within(sidebar()).queryByRole('link', { name: 'Audit' })).not.toBeInTheDocument()
  })

  it('shows an admin the Admin group with Audit', () => {
    setUser(['admin'])
    renderShell()
    const group = within(sidebar()).getByRole('list', { name: 'Admin' })
    expect(within(group).getByRole('link', { name: 'Audit' })).toHaveAttribute('href', '/admin/audit')
    expect(within(sidebar()).getByRole('link', { name: 'New estimate' })).toBeInTheDocument()
  })

  it('marks Estimates current on an estimate detail page', () => {
    setUser(['analyst'], ['estimate.create'])
    renderShell('/estimates/abc')
    const nav = sidebar()
    expect(within(nav).getByRole('link', { name: 'Estimates' })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getByRole('link', { name: 'New estimate' })).not.toHaveAttribute('aria-current')
    expect(within(nav).getByRole('link', { name: 'Sources' })).not.toHaveAttribute('aria-current')
  })

  it('marks only New estimate current at /estimates/new', () => {
    setUser(['analyst'], ['estimate.create'])
    renderShell('/estimates/new')
    const nav = sidebar()
    const current = within(nav)
      .getAllByRole('link')
      .filter((l) => l.getAttribute('aria-current') === 'page')
    expect(current).toHaveLength(1)
    expect(current[0]).toHaveAccessibleName('New estimate')
  })
})

describe('Sidebar collapse', () => {
  it('collapses, persists the choice and keeps link names', async () => {
    const user = userEvent.setup()
    setUser(['admin'])
    renderShell()
    const collapse = screen.getByRole('button', { name: 'Collapse sidebar' })
    expect(collapse).toHaveAttribute('aria-expanded', 'true')
    await user.click(collapse)

    const expand = screen.getByRole('button', { name: 'Expand sidebar' })
    expect(expand).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('button', { name: 'Collapse sidebar' })).not.toBeInTheDocument()
    expect(localStorage.getItem(KEY)).toBe('1')

    const nav = sidebar()
    for (const name of ['Estimates', 'New estimate', 'Sources', 'Audit']) {
      expect(within(nav).getByRole('link', { name })).toHaveAttribute('aria-label', name)
    }
    expect(within(nav).getByRole('list', { name: 'Admin' })).toBeInTheDocument()

    await user.click(expand)
    expect(screen.getByRole('button', { name: 'Collapse sidebar' })).toBeInTheDocument()
    expect(localStorage.getItem(KEY)).toBe('0')
  })

  it('starts collapsed when the stored value is "1"', () => {
    localStorage.setItem(KEY, '1')
    renderShell()
    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeInTheDocument()
    expect(within(sidebar()).getByRole('link', { name: 'Estimates' })).toHaveAttribute('aria-label', 'Estimates')
  })
})

describe('Mobile navigation', () => {
  it('opens a Menu dialog with the main nav and closes it on navigation', async () => {
    const user = userEvent.setup()
    renderShell()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Open menu' }))

    const dialog = screen.getByRole('dialog', { name: 'Menu' })
    const nav = within(dialog).getByRole('navigation', { name: 'Main' })
    // Both the sidebar and the sheet render a "Main" nav.
    expect(screen.getAllByRole('navigation', { name: 'Main', hidden: true })).toHaveLength(2)

    await user.click(within(nav).getByRole('link', { name: 'Sources' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(within(sidebar()).getByRole('link', { name: 'Sources' })).toHaveAttribute('aria-current', 'page')
  })
})

describe('User menu', () => {
  it('shows the user and signs out', async () => {
    const user = userEvent.setup()
    renderShell()
    const trigger = screen.getByRole('button', { name: /Alice Example/ })
    expect(screen.queryByText('alice@example.com')).not.toBeInTheDocument()

    trigger.focus()
    await user.keyboard('{Enter}')
    const menu = await screen.findByRole('menu')
    expect(within(menu).getByText('alice@example.com')).toBeInTheDocument()
    const item = within(menu).getByRole('menuitem', { name: 'Sign out' })

    await user.click(item)
    await waitFor(() => expect(signOut).toHaveBeenCalledTimes(1))
    expect(await screen.findByText('Login page')).toBeInTheDocument()
  })
})

describe('PageHeader', () => {
  it('renders the title, breadcrumbs and actions', () => {
    render(
      <MemoryRouter>
        <PageHeader
          title="Estimate detail"
          description="All figures sourced."
          breadcrumbs={[{ label: 'Estimates', to: '/' }, { label: 'EV chargers' }]}
          actions={<button type="button">Export</button>}
        />
      </MemoryRouter>,
    )
    expect(screen.getByRole('heading', { level: 1, name: 'Estimate detail' })).toBeInTheDocument()
    const crumbs = screen.getByRole('navigation', { name: 'Breadcrumb' })
    expect(within(crumbs).getByRole('link', { name: 'Estimates' })).toHaveAttribute('href', '/')
    expect(within(crumbs).queryByRole('link', { name: 'EV chargers' })).not.toBeInTheDocument()
    expect(within(crumbs).getByText('EV chargers')).toHaveAttribute('aria-current', 'page')
    expect(screen.getByText('All figures sourced.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Export' })).toBeInTheDocument()
  })

  it('omits breadcrumbs when none are given', () => {
    render(
      <MemoryRouter>
        <PageHeader title="Sources" />
      </MemoryRouter>,
    )
    expect(screen.queryByRole('navigation', { name: 'Breadcrumb' })).not.toBeInTheDocument()
  })
})

describe('NotFoundPage', () => {
  it('offers a way back to estimates', () => {
    render(
      <MemoryRouter>
        <NotFoundPage />
      </MemoryRouter>,
    )
    expect(screen.getByRole('heading', { level: 1, name: 'Page not found' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Go to estimates' })).toHaveAttribute('href', '/')
  })
})

describe('ErrorPage', () => {
  function renderRouter(route: Parameters<typeof createMemoryRouter>[0][number]) {
    const router = createMemoryRouter([{ path: '/', errorElement: <ErrorPage />, ...route }], { initialEntries: ['/'] })
    render(<RouterProvider router={router} />)
  }

  it('shows a generic error when an element throws', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    function Boom(): never {
      throw new Error('kaboom')
    }
    renderRouter({ element: <Boom /> })
    expect(await screen.findByRole('heading', { name: 'Something went wrong' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reload page' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Go to estimates' })).toHaveAttribute('href', '/')
    vi.restoreAllMocks()
  })

  it('shows a generic error when a loader throws', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    renderRouter({
      loader: () => {
        throw new Error('loader failed')
      },
      element: <p>Never</p>,
    })
    expect(await screen.findByRole('heading', { name: 'Something went wrong' })).toBeInTheDocument()
    expect(screen.queryByText('Never')).not.toBeInTheDocument()
    vi.restoreAllMocks()
  })

  it('shows Page not found for a thrown 404 response', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    renderRouter({
      loader: () => {
        throw new Response('', { status: 404 })
      },
      element: <p>Never</p>,
    })
    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    expect(screen.getAllByRole('main')).toHaveLength(1)
    expect(screen.queryByRole('heading', { name: 'Something went wrong' })).not.toBeInTheDocument()
    vi.restoreAllMocks()
  })
})

describe('Route chrome', () => {
  it('sets the document title from the route and refines it with the page heading', async () => {
    renderShell('/sources')
    expect(document.title).toBe('Sources · TamSquare')
  })

  it('moves focus to <main> and announces the page after navigating', async () => {
    const user = userEvent.setup()
    setUser(['analyst'], ['estimate.create'])
    render(
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="*" element={<h1>Some page</h1>} />
          </Route>
        </Routes>
      </MemoryRouter>,
    )
    await user.click(within(sidebar()).getByRole('link', { name: 'New estimate' }))
    expect(screen.getByRole('main')).toHaveFocus()
    expect(document.title).toBe('Some page · TamSquare')
    await waitFor(() => expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent('Some page'))
  })
})

describe('Offline banner', () => {
  it('appears while the browser is offline and goes away when it is back', async () => {
    renderShell()
    expect(screen.queryByText('You are offline')).not.toBeInTheDocument()
    const online = vi.spyOn(window.navigator, 'onLine', 'get').mockReturnValue(false)
    window.dispatchEvent(new Event('offline'))
    expect(await screen.findByText('You are offline')).toBeInTheDocument()
    online.mockReturnValue(true)
    window.dispatchEvent(new Event('online'))
    await waitFor(() => expect(screen.queryByText('You are offline')).not.toBeInTheDocument())
    online.mockRestore()
  })
})
