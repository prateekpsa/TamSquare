import { RotateCw } from 'lucide-react'
import { useEffect } from 'react'
import { isRouteErrorResponse, Link, useRouteError } from 'react-router'
import { ApiError } from '../api/client'
import { Logo } from '../components/brand/Logo'
import { brand } from '../theme/brand'
import { AccentRule } from '../components/brand/AccentRule'
import { Button } from '../components/ui/Button'
import { buttonClass } from '../components/ui/buttonStyles'
import NotFoundPage from './NotFoundPage'

/** A lazy chunk that no longer exists usually means a new version was deployed. */
const isStaleChunk = (e: unknown) =>
  e instanceof Error && /dynamically imported module|Importing a module script failed|error loading dynamically/i.test(e.message)

/**
 * Router errorElement: replaces React Router's developer error screen.
 * Default: a full page, for errors outside the shell (login, shell itself).
 * `inline`: for a page error inside the shell, so the top bar and sidebar stay usable.
 */
export default function ErrorPage({ inline = false }: { inline?: boolean }) {
  const error = useRouteError()
  const notFound = isRouteErrorResponse(error) && error.status === 404
  const stale = isStaleChunk(error)
  useEffect(() => {
    document.title = `${notFound ? 'Page not found' : stale ? 'New version available' : 'Something went wrong'} · ${brand.productName}`
  }, [notFound, stale])
  if (notFound && inline) return <NotFoundPage />
  if (notFound) {
    return (
      <main className="flex min-h-dvh flex-col items-center justify-center bg-surface-muted px-4">
        <Logo variant="horizontal" size="md" />
        <NotFoundPage />
      </main>
    )
  }
  const requestId = error instanceof ApiError ? error.requestId : undefined
  const detail = error instanceof Error ? error.message : isRouteErrorResponse(error) ? `${error.status} ${error.statusText}`.trim() : undefined
  const Wrapper = inline ? 'div' : 'main'
  return (
    <Wrapper className={inline ? 'flex justify-center py-8' : 'flex min-h-dvh items-center justify-center bg-surface-muted p-4'}>
      <div role="alert" className="w-full max-w-dialog space-y-4 rounded-lg border border-border bg-surface p-8 shadow-xs">
        {!inline && <Logo variant="horizontal" size="sm" />}
        <div className="space-y-2">
          <h1 className="text-2xl">{stale ? 'A new version is available' : 'Something went wrong'}</h1>
          <AccentRule />
        </div>
        <p className="text-fg-muted">
          {stale
            ? 'TamSquare was updated while this page was open. Reload to continue.'
            : 'This page could not be shown. Reloading usually fixes it; if not, tell your administrator.'}
        </p>
        {requestId && <p className="font-mono text-xs text-fg-muted">Request ID: {requestId}</p>}
        {!stale && detail && (
          <details className="text-sm text-fg-muted">
            <summary className="cursor-pointer rounded-sm">Technical details</summary>
            <p className="mt-2 font-mono text-xs wrap-break-word">{detail}</p>
          </details>
        )}
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => window.location.reload()}>
            <RotateCw aria-hidden /> Reload page
          </Button>
          <Link to="/" className={buttonClass({ variant: 'secondary' })} reloadDocument>
            Go to estimates
          </Link>
        </div>
      </div>
    </Wrapper>
  )
}
