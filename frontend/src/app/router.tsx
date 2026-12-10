// oxlint-disable react/only-export-components -- lazy route modules
import { lazy, Suspense, type ReactNode } from 'react'
import { createBrowserRouter, Navigate } from 'react-router'
import { ProtectedRoute } from '../auth/ProtectedRoute'
import { Spinner } from '../components/ui/Spinner'
import { Layout } from './Layout'

const LoginPage = lazy(() => import('../features/auth/pages/LoginPage'))
const EstimateListPage = lazy(() => import('../features/estimates/pages/EstimateListPage'))
const NewEstimatePage = lazy(() => import('../features/estimates/pages/NewEstimatePage'))
const EstimateDetailPage = lazy(() => import('../features/estimates/pages/EstimateDetailPage'))
const SourcesPage = lazy(() => import('../features/sources/pages/SourcesPage'))
const AuditPage = lazy(() => import('../features/admin/pages/AuditPage'))

const page = (node: ReactNode) => (
  <Suspense
    fallback={
      <div className="flex min-h-[40vh] items-center justify-center">
        <Spinner />
      </div>
    }
  >
    {node}
  </Suspense>
)

export const routes = [
  { path: '/login', element: page(<LoginPage />) },
  {
    element: (
      <ProtectedRoute>
        <Layout />
      </ProtectedRoute>
    ),
    children: [
      { path: '/', element: page(<EstimateListPage />) },
      { path: '/estimates', element: <Navigate to="/" replace /> },
      { path: '/estimates/new', element: page(<NewEstimatePage />) },
      { path: '/estimates/:id', element: page(<EstimateDetailPage />) },
      { path: '/sources', element: page(<SourcesPage />) },
      {
        path: '/admin/audit',
        element: <ProtectedRoute role="admin">{page(<AuditPage />)}</ProtectedRoute>,
      },
      { path: '*', element: <p className="text-slate-600">Page not found.</p> },
    ],
  },
]

export const createAppRouter = () => createBrowserRouter(routes)
