import type { ReactNode } from 'react'
import { Link, Navigate, useLocation } from 'react-router'
import { Logo } from '../components/brand/Logo'
import { buttonClass } from '../components/ui/buttonStyles'
import { Callout } from '../components/ui/Callout'
import { ErrorState } from '../components/ui/ErrorState'
import { Spinner } from '../components/ui/Spinner'
import { useAuth } from './AuthProvider'

/** Renders a loading state until /auth/me resolves, so protected pages never flash. */
export function ProtectedRoute({ children, role }: { children: ReactNode; role?: string }) {
  const { user, loading, unreachable, signedOutByUser, retry } = useAuth()
  const location = useLocation()
  if (loading)
    return (
      <div className="flex min-h-dvh items-center justify-center bg-surface-muted">
        <Spinner label="Checking your session…" />
      </div>
    )
  if (!user && unreachable)
    return (
      <main className="flex min-h-dvh flex-col items-center justify-center gap-6 bg-surface-muted p-4">
        <Logo variant="horizontal" size="md" />
        <div className="w-full max-w-dialog">
          <ErrorState title="Could not reach TamSquare" error={new TypeError('unreachable') /* TypeError reads as "could not reach the server" */} onRetry={retry} />
        </div>
      </main>
    )
  if (!user) {
    // After the user's own sign-out, a plain login page: there is no page to "continue" to.
    const next = signedOutByUser ? '' : `?next=${encodeURIComponent(location.pathname + location.search)}`
    return <Navigate to={`/login${next}`} replace />
  }
  if (role && !user.roles.includes(role) && !user.roles.includes('admin'))
    return (
      <div>
        <h1 className="mb-4 text-2xl">Access denied</h1>
        <Callout
          tone="warning"
          title="You do not have access to this page."
          action={
            <Link to="/" className={buttonClass({ variant: 'secondary', size: 'sm' })}>
              Go to estimates
            </Link>
          }
        >
          Ask an administrator if you need it.
        </Callout>
      </div>
    )
  return <>{children}</>
}
