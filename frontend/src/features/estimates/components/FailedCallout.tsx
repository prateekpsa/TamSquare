import { Link } from 'react-router'
import type { EstimateStep } from '../../../api/types'
import { RotateCw } from 'lucide-react'
import { Button, buttonClass, Callout } from '../../../components/ui'
import { errorMessage, failedStepReason } from './errorMessages'
import { stepLabel } from './steps'

export const RETRY_BUTTON_ID = 'retry-estimate'

/** What the viewer may do about a failed run (the server enforces it; this only shapes the UI). */
export interface RetryProps {
  /** Present when this viewer may retry and retries are left. */
  onRetry?: () => void
  pending?: boolean
  error?: string | null
  /** The retry cap was reached: say so instead of offering the button. */
  exhausted?: boolean
}

/** Why a run stopped, in plain language, with the raw code for support and a way to try again. */
export default function FailedCallout({
  status,
  errorCode,
  steps,
  retry,
}: {
  status: 'failed' | 'cancelled'
  errorCode?: string | null
  steps?: EstimateStep[] | null
  retry?: RetryProps
}) {
  const failed = status === 'failed'
  const reason = failedStepReason(steps)
  const failedStep = steps?.find((s) => s.status === 'failed')
  return (
    <Callout
      role="status"
      tone={failed ? 'danger' : 'info'}
      title={failed ? 'This estimate failed' : 'This estimate was cancelled'}
      action={
        <div className="flex flex-wrap items-center gap-2">
          {failed && retry?.onRetry && (
            <Button id={RETRY_BUTTON_ID} size="sm" loading={retry.pending} onClick={retry.onRetry}>
              <RotateCw aria-hidden />
              Retry
            </Button>
          )}
          <Link
            to="/estimates/new"
            className={buttonClass({ variant: failed && !retry?.onRetry ? 'primary' : 'secondary', size: 'sm' })}
          >
            Start a new estimate
          </Link>
        </div>
      }
    >
      <p>{failed || errorCode ? errorMessage(errorCode) : 'The run was stopped before it finished.'}</p>
      {failedStep && <p className="mt-1 text-fg-muted">It stopped at: {stepLabel(failedStep.step)}.</p>}
      {reason && <p className="mt-1 text-fg-muted">Details: {reason}</p>}
      {errorCode && <p className="mt-1 font-mono text-xs text-fg-muted">Code: {errorCode}</p>}
      {failed && retry?.exhausted && (
        <p className="mt-1 text-fg-muted">This estimate has been retried the maximum number of times.</p>
      )}
      {failed && retry?.error && (
        <p role="alert" className="mt-2 font-medium text-danger-fg">
          {retry.error}
        </p>
      )}
    </Callout>
  )
}
