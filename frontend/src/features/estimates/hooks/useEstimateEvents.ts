import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { apiUrl } from '../../../api/client'
import { getEstimate } from '../../../api/results'
import { ESTIMATE_EVENT_TYPES, TERMINAL_STATUSES, type EstimateStatus } from '../../../api/types'
import { estimateKeys } from '../queryKeys'
import { publishStreamMode } from './streamState'

export type EventsMode = 'connecting' | 'live' | 'polling' | 'done'

const HEARTBEAT_TIMEOUT_MS = 45_000 // server sends one every 15 s
const MAX_RECONNECTS = 4
const POLL_MS = 3_000

/**
 * Live progress for an estimate. SSE first (the browser resumes with Last-Event-ID);
 * if the stream closes with an error or goes quiet, reconnect with backoff passing
 * ?last_event_id, and after MAX_RECONNECTS fall back to polling GET /estimates/:id.
 * Every event invalidates the estimate query so the server's `steps` stay the truth.
 */
export function useEstimateEvents(id: string) {
  const qc = useQueryClient()
  const [mode, setMode] = useState<EventsMode>(typeof EventSource === 'undefined' ? 'polling' : 'connecting')
  const lastId = useRef<string | null>(null)

  const estimate = useQuery({
    queryKey: estimateKeys.detail(id),
    queryFn: ({ signal }) => getEstimate(id, signal),
    refetchInterval: (q) => {
      const s = q.state.data?.status
      return mode === 'polling' && !(s && TERMINAL_STATUSES.includes(s)) ? POLL_MS : false
    },
  })
  const status: EstimateStatus | undefined = estimate.data?.status
  const terminal = !!status && TERMINAL_STATUSES.includes(status)

  useEffect(() => {
    if (typeof EventSource === 'undefined') return
    let es: EventSource | null = null
    let attempts = 0
    let closed = false
    let watchdog: ReturnType<typeof setTimeout> | undefined
    let retryTimer: ReturnType<typeof setTimeout> | undefined
    let refetchTimer: ReturnType<typeof setTimeout> | undefined
    // Coalesce bursts (e.g. replayed events) into one refetch.
    const refetchSoon = () => {
      clearTimeout(refetchTimer)
      refetchTimer = setTimeout(() => void qc.invalidateQueries({ queryKey: estimateKeys.detail(id) }), 250)
    }

    const stop = () => {
      clearTimeout(watchdog)
      es?.close()
      es = null
    }
    const finish = (m: EventsMode) => {
      closed = true
      stop()
      setMode(m)
    }
    // A replay from the start also passes a `failed` that a later retry superseded. Stop only
    // when the server confirms the estimate is still failed (or cannot be reached).
    const finishIfStillFailed = async () => {
      try {
        const fresh = await qc.fetchQuery({
          queryKey: estimateKeys.detail(id),
          queryFn: ({ signal }) => getEstimate(id, signal),
          staleTime: 0,
        })
        if (!TERMINAL_STATUSES.includes(fresh.status)) return
      } catch {
        /* treat the failure as final */
      }
      if (closed) return
      void qc.invalidateQueries({ queryKey: estimateKeys.all })
      finish('done')
    }
    const retry = () => {
      stop()
      if (closed) return
      if (++attempts > MAX_RECONNECTS) return finish('polling')
      setMode('connecting')
      retryTimer = setTimeout(connect, Math.min(1000 * 2 ** (attempts - 1), 15_000))
    }
    const arm = () => {
      clearTimeout(watchdog)
      watchdog = setTimeout(retry, HEARTBEAT_TIMEOUT_MS)
    }

    function connect() {
      const url = apiUrl(`/estimates/${id}/events`)
      es = new EventSource(lastId.current ? `${url}?last_event_id=${encodeURIComponent(lastId.current)}` : url, {
        withCredentials: true,
      })
      es.onopen = () => {
        attempts = 0
        setMode('live')
        arm()
      }
      // CONNECTING → the browser is retrying itself (with Last-Event-ID); CLOSED → we retry.
      es.onerror = () => {
        if (es?.readyState === EventSource.CLOSED) retry()
      }
      for (const type of ESTIMATE_EVENT_TYPES) {
        es.addEventListener(type, (msg: MessageEvent<string>) => {
          arm()
          if (msg.lastEventId) lastId.current = msg.lastEventId
          if (type === 'heartbeat') return
          let data: Record<string, unknown> = {}
          try {
            data = JSON.parse(msg.data || '{}')
          } catch {
            /* ignore malformed payloads */
          }
          refetchSoon()
          if (type === 'codes_proposed') void qc.invalidateQueries({ queryKey: estimateKeys.codeMappings(id) })
          if (type === 'failed') {
            void finishIfStillFailed()
          } else if (type === 'completed' || (type === 'status_changed' && data.status === 'cancelled')) {
            void qc.invalidateQueries({ queryKey: estimateKeys.all })
            finish('done')
          }
        })
      }
    }

    connect()
    return () => {
      closed = true
      clearTimeout(retryTimer)
      clearTimeout(refetchTimer)
      stop()
    }
  }, [id, qc])

  const effectiveMode: EventsMode = terminal ? 'done' : mode
  // Tell useEstimate whether this hook is already keeping the query fresh (it must not poll too).
  useEffect(() => {
    publishStreamMode(id, effectiveMode)
    return () => publishStreamMode(id, null)
  }, [id, effectiveMode])

  return { estimate: estimate.data, status, mode: effectiveMode, isLoading: estimate.isPending, error: estimate.error }
}
