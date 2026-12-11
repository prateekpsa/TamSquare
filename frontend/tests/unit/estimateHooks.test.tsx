import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { apiFetch } from '../../src/api/client'
import type { Estimate } from '../../src/api/types'
import { estimateKey, NARRATIVE_POLL_LIMIT_MS, useApplyRevision, useEstimate } from '../../src/features/estimates/hooks/useEstimate'
import { publishStreamMode } from '../../src/features/estimates/hooks/streamState'

vi.mock('../../src/api/client', async (orig) => ({
  ...(await orig<typeof import('../../src/api/client')>()),
  apiFetch: vi.fn(),
}))
const fetchMock = vi.mocked(apiFetch)

const base = (over: Partial<Estimate> = {}) =>
  ({ id: 'e1', status: 'completed', current_revision: 2, results: [], narrative: { html: '<p>x</p>', stale: false }, ...over }) as unknown as Estimate

function setup() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  return { qc, wrapper }
}

describe('useApplyRevision (F3)', () => {
  afterEach(() => vi.clearAllMocks())

  it('cancels an in-flight refetch so its older response cannot roll the cache back', async () => {
    const { qc, wrapper } = setup()
    qc.setQueryData(estimateKey('e1'), base())
    // A refetch that is still pending, and would resolve with the OLD revision.
    let release!: (e: Estimate) => void
    fetchMock.mockImplementation(() => new Promise((res) => { release = res as (e: Estimate) => void }))
    const pending = qc.fetchQuery({ queryKey: estimateKey('e1'), queryFn: () => apiFetch('x'), staleTime: 0 }).catch(() => undefined)

    const { result } = renderHook(() => useApplyRevision('e1'), { wrapper })
    await act(async () => {
      await result.current({ revision: 3, results: [] })
    })
    release(base({ current_revision: 2 }))
    await pending
    expect(qc.getQueryData<Estimate>(estimateKey('e1'))?.current_revision).toBe(3)
  })
})

describe('useEstimate narrative polling (F7)', () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }))
  afterEach(() => {
    vi.useRealTimers()
    vi.clearAllMocks()
  })

  it('stops polling a stale narrative after the limit and reports that it gave up', async () => {
    const { wrapper } = setup()
    fetchMock.mockResolvedValue(base({ narrative: { html: '<p>x</p>', stale: true } }))
    const { result } = renderHook(() => useEstimate('e1'), { wrapper })
    await act(async () => { await vi.advanceTimersByTimeAsync(100) })
    expect(result.current.narrativeGaveUp).toBe(false)

    await act(async () => { await vi.advanceTimersByTimeAsync(NARRATIVE_POLL_LIMIT_MS + 5000) })
    expect(result.current.narrativeGaveUp).toBe(true)

    const calls = fetchMock.mock.calls.length
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000) })
    expect(fetchMock.mock.calls.length).toBe(calls) // no further polling
  })

  it('does not poll a fresh narrative', async () => {
    const { wrapper } = setup()
    fetchMock.mockResolvedValue(base())
    renderHook(() => useEstimate('e1'), { wrapper })
    await act(async () => { await vi.advanceTimersByTimeAsync(20_000) })
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})

describe('useEstimate polling while a run is active', () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }))
  afterEach(() => {
    publishStreamMode('e1', null)
    vi.useRealTimers()
    vi.clearAllMocks()
  })
  const running = () => base({ status: 'running', narrative: null })

  it('polls every few seconds when there is no progress stream', async () => {
    const { wrapper } = setup()
    fetchMock.mockResolvedValue(running())
    renderHook(() => useEstimate('e1'), { wrapper })
    await act(async () => { await vi.advanceTimersByTimeAsync(9_000) })
    expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(3)
  })

  it('does not poll while the live connection is up, and resumes when it drops', async () => {
    const { wrapper } = setup()
    fetchMock.mockResolvedValue(running())
    renderHook(() => useEstimate('e1'), { wrapper })
    await act(async () => { await vi.advanceTimersByTimeAsync(100) })
    act(() => publishStreamMode('e1', 'live'))
    const calls = fetchMock.mock.calls.length
    await act(async () => { await vi.advanceTimersByTimeAsync(20_000) })
    expect(fetchMock.mock.calls.length).toBe(calls)

    // The stream went away (or fell back to polling elsewhere is covered by its own hook): this hook polls again.
    act(() => publishStreamMode('e1', 'connecting'))
    await act(async () => { await vi.advanceTimersByTimeAsync(9_000) })
    expect(fetchMock.mock.calls.length).toBeGreaterThan(calls)
  })

  it('returns only the fields the page reads', () => {
    const { wrapper } = setup()
    fetchMock.mockResolvedValue(base())
    const { result } = renderHook(() => useEstimate('e1'), { wrapper })
    expect(Object.keys(result.current).sort()).toEqual(['data', 'error', 'isError', 'isPending', 'narrativeGaveUp', 'refetch'])
  })
})
