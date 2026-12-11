import { Link } from 'react-router'
import type { EstimateStep } from '../../../api/types'
import { buttonClass, Callout } from '../../../components/ui'
import { errorMessage, failedStepReason } from './errorMessages'
import { stepLabel } from './steps'

/** Why a run stopped, in plain language, with the raw code for support and a way to start again. */
export default function FailedCallout({
  status,
  errorCode,
  steps,
}: {
  status: 'failed' | 'cancelled'
  errorCode?: string | null
  steps?: EstimateStep[] | null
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
        <Link to="/estimates/new" className={buttonClass({ variant: failed ? 'primary' : 'secondary', size: 'sm' })}>
          Start a new estimate
        </Link>
      }
    >
      <p>{failed || errorCode ? errorMessage(errorCode) : 'The run was stopped before it finished.'}</p>
      {failedStep && <p className="mt-1 text-fg-muted">It stopped at: {stepLabel(failedStep.step)}.</p>}
      {reason && <p className="mt-1 text-fg-muted">Details: {reason}</p>}
      {errorCode && <p className="mt-1 font-mono text-xs text-fg-muted">Code: {errorCode}</p>}
    </Callout>
  )
}
