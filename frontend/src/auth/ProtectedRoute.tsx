import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'
import { Spinner } from '../components/ui/Spinner'
import { useAuth } from './AuthProvider'

/** Renders a loading state until /auth/me resolves, so protected pages never flash. */
export function ProtectedRoute({ children, role }: { children: ReactNode; role?: string }) {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading)
    return (
      <div className="flex min-h-[50vh] items-center justify-center">
        <Spinner label="Checking your session…" />
      </div>
    )
  if (!user) {
    const next = encodeURIComponent(location.pathname + location.search)
    return <Navigate to={`/login?next=${next}`} replace />
  }
  if (role && !user.roles.includes(role) && !user.roles.includes('admin'))
    return <p className="p-8 text-slate-600">You do not have access to this page.</p>
  return <>{children}</>
}
