import { useCallback, useContext, useEffect } from 'react'
import { UNSAFE_DataRouterContext, useBlocker } from 'react-router'
import { ConfirmDialog } from '../../../components/ui'
import { DISCARD_DESCRIPTION, DISCARD_TITLE } from './useDirtyRegistry'

/** The browser's own "leave site?" prompt covers closing the tab or reloading. */
function useBeforeUnload(dirty: boolean) {
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])
}

function RouteBlocker({ dirty }: { dirty: boolean }) {
  // Only a change of page counts: switching a tab changes the query string, which the page guards itself.
  const blocker = useBlocker(
    useCallback(({ currentLocation, nextLocation }) => dirty && currentLocation.pathname !== nextLocation.pathname, [dirty]),
  )
  return (
    <ConfirmDialog
      open={blocker.state === 'blocked'}
      onOpenChange={(open) => !open && blocker.state === 'blocked' && blocker.reset()}
      title={DISCARD_TITLE}
      description={DISCARD_DESCRIPTION}
      confirmLabel="Discard changes"
      cancelLabel="Keep editing"
      tone="danger"
      onConfirm={() => blocker.state === 'blocked' && blocker.proceed()}
    />
  )
}

/**
 * Asks before leaving the page while `dirty`: the browser prompt for reload and close, and the
 * "Discard your changes?" dialog for in-app navigation. Needs a data router (the app uses one);
 * without it only the browser prompt applies.
 */
export function LeaveGuard({ dirty }: { dirty: boolean }) {
  const inDataRouter = useContext(UNSAFE_DataRouterContext) != null
  useBeforeUnload(dirty)
  return inDataRouter ? <RouteBlocker dirty={dirty} /> : null
}
