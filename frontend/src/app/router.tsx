// oxlint-disable react/only-export-components -- lazy route modules
import { lazy, Suspense, type ComponentProps, type ReactNode } from 'react'
import { createBrowserRouter, Navigate, useLocation } from 'react-router'
import { ProtectedRoute } from '../auth/ProtectedRoute'
import { AppShell } from '../components/layout/AppShell'
import { PageSkeleton } from '../components/layout/PageSkeleton'
import { Spinner } from '../components/ui/Spinner'
import ErrorPage from './ErrorPage'
import NotFoundPage from './NotFoundPage'

const LoginPage = lazy(() => import('../features/auth/pages/LoginPage'))
const EstimateListPage = lazy(() => import('../features/estimates/pages/EstimateListPage'))
const NewEstimatePage = lazy(() => import('../features/estimates/pages/NewEstimatePage'))
const EstimateDetailPage = lazy(() => import('../features/estimates/pages/EstimateDetailPage'))
const SourcesPage = lazy(() => import('../features/sources/pages/SourcesPage'))
const AuditPage = lazy(() => import('../features/admin/pages/AuditPage'))
const UsersPage = lazy(() => import('../features/admin/pages/UsersPage'))
// Dev builds only: the import is dropped from production bundles.
const StyleguidePage = import.meta.env.DEV ? lazy(() => import('../dev/StyleguidePage')) : null

/** `/estimates` is the list at `/`; keep the query so shared filter links still work. */
function EstimatesRedirect() {
  const { search } = useLocation()
  return <Navigate to={{ pathname: '/', search }} replace />
}

const page = (node: ReactNode, variant?: ComponentProps<typeof PageSkeleton>['variant']) => (
  <Suspense fallback={<PageSkeleton variant={variant} />}>{node}</Suspense>
)

export const routes = [
  { path: '/login', element: (
      <Suspense
        fallback={
          <div className="flex min-h-dvh items-center justify-center bg-surface-muted">
            <Spinner label="Loading…" />
          </div>
        }
      >
        <LoginPage />
      </Suspense>
    ), errorElement: <ErrorPage /> },
  ...(StyleguidePage ? [{ path: '/_styleguide', element: page(<StyleguidePage />), errorElement: <ErrorPage /> }] : []),
  {
    element: (
      <ProtectedRoute>
        <AppShell />
      </ProtectedRoute>
    ),
    errorElement: <ErrorPage />,
    children: [
      {
        // A page that throws is replaced by the error card inside <main>; the top bar and sidebar stay.
        errorElement: <ErrorPage inline />,
        children: [
          { path: '/', element: page(<EstimateListPage />, 'list') },
          { path: '/estimates', element: <EstimatesRedirect /> },
          { path: '/estimates/new', element: page(<NewEstimatePage />) },
          { path: '/estimates/:id', element: page(<EstimateDetailPage />, 'detail') },
          { path: '/sources', element: page(<SourcesPage />, 'list') },
          {
            path: '/admin/users',
            element: <ProtectedRoute role="admin">{page(<UsersPage />, 'list')}</ProtectedRoute>,
          },
          {
            path: '/admin/audit',
            element: <ProtectedRoute role="admin">{page(<AuditPage />, 'list')}</ProtectedRoute>,
          },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
]

export const createAppRouter = () => createBrowserRouter(routes)
