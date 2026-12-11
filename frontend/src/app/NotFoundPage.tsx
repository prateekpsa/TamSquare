import { ArrowLeft, Compass } from 'lucide-react'
import { Link, useNavigate } from 'react-router'
import { usePermissions } from '../auth/usePermissions'
import { buttonClass } from '../components/ui/buttonStyles'

/** React Router keeps the position in the session history; above 0 means there is a page to go back to. */
const canGoBack = () => {
  const idx = (window.history.state as { idx?: number } | null)?.idx
  return typeof idx === 'number' && idx > 0
}

/** Unknown route inside the signed-in shell. */
export default function NotFoundPage() {
  const navigate = useNavigate()
  const { has } = usePermissions()
  return (
    <section className="flex flex-col items-center gap-3 py-16 text-center">
      <span aria-hidden className="inline-flex size-12 items-center justify-center rounded-full bg-surface-brand text-primary">
        <Compass className="size-6" />
      </span>
      <h1 className="text-2xl">Page not found</h1>
      <p className="max-w-prose text-fg-muted">The link may be out of date, or the page may have moved.</p>
      <div className="mt-2 flex flex-wrap justify-center gap-2">
        <Link to="/" className={buttonClass({ variant: 'primary' })}>
          Go to estimates
        </Link>
        {has('estimate.create') && (
          <Link to="/estimates/new" className={buttonClass({ variant: 'secondary' })}>
            New estimate
          </Link>
        )}
        {canGoBack() && (
          <button type="button" onClick={() => navigate(-1)} className={buttonClass({ variant: 'ghost' })}>
            <ArrowLeft aria-hidden /> Go back
          </button>
        )}
      </div>
    </section>
  )
}
