import { XCircle } from 'lucide-react'
import { ApiError } from '../../api/client'
import { Button } from './Button'

export function ErrorState({
  title = 'Something went wrong',
  error,
  onRetry,
}: {
  title?: string
  error?: unknown
  onRetry?: () => void
}) {
  const message =
    error instanceof ApiError && error.status === 404
      ? 'Not found, or you do not have access.'
      : error instanceof ApiError && error.status === 403
        ? 'You do not have permission to see this.'
        : // fetch() rejects with a TypeError when the network is down or the server is unreachable.
          error instanceof TypeError
          ? 'Could not reach TamSquare. Check your connection and try again.'
          : error instanceof Error
            ? error.message
            : undefined
  const requestId = error instanceof ApiError ? error.requestId : undefined
  return (
    <div role="alert" className="flex flex-col items-center gap-2 rounded-lg border border-danger-border bg-danger-bg p-6 text-center">
      <XCircle aria-hidden className="size-6 text-danger-fg" />
      <p className="font-semibold text-danger-fg">{title}</p>
      {message && <p className="text-sm text-fg">{message}</p>}
      {requestId && <p className="font-mono text-xs text-fg-muted">Request ID: {requestId}</p>}
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}
