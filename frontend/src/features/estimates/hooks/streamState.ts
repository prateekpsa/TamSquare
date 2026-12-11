import { useSyncExternalStore } from 'react'
import type { EventsMode } from './useEstimateEvents'

/**
 * Which estimates have a progress stream that already keeps the estimate query fresh.
 * `useEstimateEvents` publishes its mode here; `useEstimate` reads it so the two never poll the
 * same query at once (react-query would run both intervals).
 */
const modes = new Map<string, EventsMode>()
const listeners = new Set<() => void>()

export function publishStreamMode(id: string, mode: EventsMode | null) {
  if (mode === null) modes.delete(id)
  else modes.set(id, mode)
  listeners.forEach((l) => l())
}

/** The stream is live, or the stream hook is polling for us: either way the page must not poll as well. */
const covers = (id: string) => {
  const m = modes.get(id)
  return m === 'live' || m === 'polling'
}

const subscribe = (cb: () => void) => {
  listeners.add(cb)
  return () => void listeners.delete(cb)
}

export function useStreamCoversPolling(id: string): boolean {
  return useSyncExternalStore(subscribe, () => covers(id), () => false)
}
