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
      : error instanceof Error
        ? error.message
        : undefined
  const requestId = error instanceof ApiError ? error.requestId : undefined
  return (
    <div role="alert" className="flex flex-col items-center gap-2 rounded-lg border border-red-200 bg-red-50 p-6 text-center">
      <p className="font-medium text-red-800">{title}</p>
      {message && <p className="text-sm text-red-700">{message}</p>}
      {requestId && <p className="text-xs text-red-600">Request ID: {requestId}</p>}
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}
