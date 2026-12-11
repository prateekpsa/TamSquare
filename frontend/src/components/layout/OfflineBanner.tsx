import { useEffect, useRef, useSyncExternalStore } from 'react'
import { toast } from 'sonner'
import { Callout } from '../ui/Callout'

function subscribe(onChange: () => void) {
  window.addEventListener('online', onChange)
  window.addEventListener('offline', onChange)
  return () => {
    window.removeEventListener('online', onChange)
    window.removeEventListener('offline', onChange)
  }
}

function useOnline(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => navigator.onLine,
    () => true,
  )
}

/** Sticky notice while the browser reports no connection; a short toast when it returns. */
export function OfflineBanner() {
  const online = useOnline()
  const wasOffline = useRef(false)
  useEffect(() => {
    if (!online) wasOffline.current = true
    else if (wasOffline.current) {
      wasOffline.current = false
      toast.success('Back online')
    }
  }, [online])
  if (online) return null
  return (
    <div className="sticky top-topbar z-(--z-sticky) mb-4">
      <Callout tone="warning" role="status" title="You are offline">
        Changes cannot be saved until your connection is back.
      </Callout>
    </div>
  )
}
