import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { AuthState } from '../../src/auth/AuthProvider'

const auth: { current: Partial<AuthState> } = { current: {} }
vi.mock('../../src/auth/AuthProvider', () => ({ useAuth: () => auth.current }))
const { ProtectedRoute } = await import('../../src/auth/ProtectedRoute')

function setup(path = '/secret') {
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/login" element={<p>Login page</p>} />
        <Route path="/secret" element={<ProtectedRoute><p>Secret</p></ProtectedRoute>} />
        <Route path="/admin" element={<ProtectedRoute role="admin"><p>Admin area</p></ProtectedRoute>} />
      </Routes>
    </MemoryRouter>,
  )
}

const me = (roles: string[]) => ({ id: '1', email: 'a@b.c', display_name: 'A', roles, permissions: [] })

describe('ProtectedRoute', () => {
  beforeEach(() => {
    auth.current = {}
  })

  it('shows a loading state, not the page, while auth resolves', () => {
    auth.current = { user: null, loading: true }
    setup()
    expect(screen.getByRole('status')).toBeInTheDocument()
    expect(screen.queryByText('Secret')).not.toBeInTheDocument()
  })

  it('redirects to /login when signed out', () => {
    auth.current = { user: null, loading: false }
    setup()
    expect(screen.getByText('Login page')).toBeInTheDocument()
  })

  it('renders children for a signed-in user', () => {
    auth.current = { user: me(['analyst']), loading: false }
    setup()
    expect(screen.getByText('Secret')).toBeInTheDocument()
  })

  it('blocks non-admins from admin routes', () => {
    auth.current = { user: me(['analyst']), loading: false }
    setup('/admin')
    expect(screen.queryByText('Admin area')).not.toBeInTheDocument()
    expect(screen.getByText(/do not have access/)).toBeInTheDocument()
  })
})

describe('ProtectedRoute when the session check could not run', () => {
  it('offers a retry instead of redirecting to login', () => {
    const retry = vi.fn()
    auth.current = { user: null, loading: false, unreachable: true, retry }
    setup()
    expect(screen.queryByText('Login page')).not.toBeInTheDocument()
    expect(screen.getByText('Could not reach TamSquare')).toBeInTheDocument()
    screen.getByRole('button', { name: 'Try again' }).click()
    expect(retry).toHaveBeenCalledTimes(1)
  })
})
