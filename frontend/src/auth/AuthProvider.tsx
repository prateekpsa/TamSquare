import { useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { ApiError, apiFetch } from '../api/client'
import type { Me } from '../api/types'

export interface AuthState {
  user: Me | null
  loading: boolean
  /** The session check failed for a reason other than being signed out (network down, server error). */
  unreachable: boolean
  /** Run the session check again after an unreachable result. */
  retry(): void
  signIn(email: string, password: string): Promise<void>
  signOut(): Promise<void>
}

const AuthContext = createContext<AuthState | null>(null)

/** Calls GET /auth/me on load; protected routes wait for it (security.md §4.1). */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null)
  const [loading, setLoading] = useState(true)
  const [unreachable, setUnreachable] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const qc = useQueryClient()

  useEffect(() => {
    let alive = true
    apiFetch<Me>('/auth/me')
      .then((me) => {
        if (!alive) return
        setUser(me)
        setUnreachable(false)
      })
      .catch((e: unknown) => {
        if (!alive) return
        setUser(null)
        // 401/403 simply mean "not signed in"; anything else (offline, 5xx) is not the user's fault,
        // so say so instead of sending them to a login form that cannot work either.
        setUnreachable(!(e instanceof ApiError && e.status < 500))
      })
      .finally(() => alive && setLoading(false))
    return () => {
      alive = false
    }
  }, [attempt])

  const retry = useCallback(() => {
    setLoading(true)
    setAttempt((n) => n + 1)
  }, [])

  const signIn = useCallback(async (email: string, password: string) => {
    const me = await apiFetch<Me>('/auth/login', { method: 'POST', body: { email, password } })
    setUser(me)
  }, [])

  const signOut = useCallback(async () => {
    try {
      await apiFetch<void>('/auth/logout', { method: 'POST' })
    } catch (e) {
      if (!(e instanceof ApiError)) throw e // already signed out server-side is fine
    } finally {
      setUser(null)
      qc.clear()
    }
  }, [qc])

  const value = useMemo(
    () => ({ user, loading, unreachable, retry, signIn, signOut }),
    [user, loading, unreachable, retry, signIn, signOut],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react/only-export-components
export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}
