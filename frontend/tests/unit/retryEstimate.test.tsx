import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, render, renderHook, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, apiFetch } from '../../src/api/client'
import type { Estimate } from '../../src/api/types'
import EstimateDetailPage from '../../src/features/estimates/pages/EstimateDetailPage'
import { useEstimateEvents } from '../../src/features/estimates/hooks/useEstimateEvents'

vi.mock('../../src/api/client', async (orig) => ({
  ...(await orig<typeof import('../../src/api/client')>()),
  apiFetch: vi.fn(),
}))
let currentUser: { id: string; roles: string[] } = { id: 'u1', roles: ['analyst'] }
vi.mock('../../src/auth/AuthProvider', () => ({
  useAuth: () => ({ user: { email: 'a@x', display_name: 'Ana', permissions: [], ...currentUser } }),
}))
const fetchMock = vi.mocked(apiFetch)

afterEach(cleanup)

const step = (name: string, status: string) => ({
  step: name,
  status,
  started_at: '2026-12-10T09:00:00Z',
  finished_at: '2026-12-10T09:01:00Z',
  detail: status === 'failed' ? { message: 'The source did not answer' } : null,
})

const failed: Estimate = {
  id: 'e1',
  question: 'Cloud accounting software for SMEs in Germany',
  spec: null,
  status: 'failed',
  confidentiality: 'confidential',
  current_revision: 0,
  error_code: 'dependency_unavailable',
  retry_count: 0,
  max_retries: 3,
  steps: [step('parse_question', 'succeeded'), step('fetch_official', 'failed')],
  results: [],
  narrative: null,
  published_comparisons: [],
  created_by: { id: 'u1', display_name: 'Ana' },
  created_at: '2026-12-10T09:00:00Z',
}
const running: Estimate = { ...failed, status: 'running', error_code: null, retry_count: 1, steps: [step('parse_question', 'succeeded')] }

/** GET /estimates/e1 returns `state.estimate`; POST /retry runs `onRetry`. */
function serve(onRetry: () => Promise<unknown>, state: { estimate: Estimate }) {
  fetchMock.mockImplementation(async (path, o) => {
    const p = String(path)
    if (o?.method === 'POST' && p === '/estimates/e1/retry') return onRetry()
    if (p === '/estimates/e1') return state.estimate
    return []
  })
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/estimates/e1']}>
        <Routes>
          <Route path="/estimates/:id" element={<EstimateDetailPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const retryCalls = () => fetchMock.mock.calls.filter(([p, o]) => o?.method === 'POST' && String(p) === '/estimates/e1/retry')

describe('Retry button on a failed estimate', () => {
  beforeEach(() => {
    fetchMock.mockReset()
    currentUser = { id: 'u1', roles: ['analyst'] }
  })

  it('retries with an Idempotency-Key, then shows the progress timeline and focuses it', async () => {
    const state = { estimate: failed }
    serve(async () => {
      state.estimate = running
      return { id: 'e1', status: 'queued', events_url: '/estimates/e1/events', created_at: '' }
    }, state)
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Retry' }))

    await waitFor(() => expect(screen.getByRole('heading', { level: 2, name: 'Progress' })).toBeInTheDocument())
    const [, opts] = retryCalls()[0]
    const headers = (opts?.headers ?? {}) as Record<string, string>
    expect(headers['Idempotency-Key']).toMatch(/^[0-9a-f-]{36}$/)
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
    expect(screen.queryByText('This estimate failed')).not.toBeInTheDocument()
    await waitFor(() => expect(document.activeElement?.id).toBe('progress-h'))
  })

  it('sends one request however often it is clicked while loading, and shows the busy state', async () => {
    let release!: (v: unknown) => void
    const state = { estimate: failed }
    serve(() => new Promise((res) => (release = res)), state)
    renderPage()
    const button = await screen.findByRole('button', { name: 'Retry' })
    await userEvent.dblClick(button)
    await userEvent.click(button)

    expect(button).toHaveAttribute('aria-disabled', 'true')
    expect(button).toHaveAttribute('aria-busy', 'true')
    expect(retryCalls()).toHaveLength(1)
    state.estimate = running
    release({ id: 'e1', status: 'queued' })
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Progress' })).toBeInTheDocument())
    expect(retryCalls()).toHaveLength(1)
  })

  it('shows the error next to the button, re-enables it and returns focus to it', async () => {
    const state = { estimate: failed }
    serve(async () => {
      throw new ApiError(409, 'invalid_state', 'An estimate that is running cannot be retried.')
    }, state)
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Retry' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('can no longer be retried')
    const button = screen.getByRole('button', { name: 'Retry' })
    expect(button).toBeEnabled()
    await waitFor(() => expect(document.activeElement).toBe(button))
  })

  it('explains the cap when the server refuses the retry', async () => {
    const state = { estimate: failed }
    serve(async () => {
      throw new ApiError(409, 'retry_limit_reached', 'limit')
    }, state)
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Retry' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('maximum number of times')
  })

  it('offers no button when the retries are used up', async () => {
    serve(async () => ({}), { estimate: { ...failed, retry_count: 3 } })
    renderPage()
    expect(await screen.findByText('This estimate failed')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
    expect(screen.getByText(/retried the maximum number of times/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Start a new estimate' })).toBeInTheDocument()
  })

  it.each([
    ['a viewer', { id: 'u1', roles: ['viewer'] }],
    ['another analyst', { id: 'u2', roles: ['analyst'] }],
  ])('is hidden from %s', async (_label, user) => {
    currentUser = user
    serve(async () => ({}), { estimate: failed })
    renderPage()
    expect(await screen.findByText('This estimate failed')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
  })

  it('is shown to an admin who did not create the estimate', async () => {
    currentUser = { id: 'u9', roles: ['admin'] }
    serve(async () => ({}), { estimate: failed })
    renderPage()
    expect(await screen.findByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('is not shown for a cancelled or completed estimate', async () => {
    serve(async () => ({}), { estimate: { ...failed, status: 'cancelled', error_code: null } })
    renderPage()
    expect(await screen.findByText('This estimate was cancelled')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
  })
})

// --- The progress stream after a retry ------------------------------------------------------

class FakeEventSource {
  static instances: FakeEventSource[] = []
  static CLOSED = 2
  readyState = 1
  url: string
  onopen: (() => void) | null = null
  onerror: (() => void) | null = null
  listeners = new Map<string, ((m: MessageEvent<string>) => void)[]>()
  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }
  addEventListener(type: string, fn: (m: MessageEvent<string>) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn])
  }
  close() {
    this.readyState = 2
  }
  emit(type: string, data: object, id: string) {
    for (const fn of this.listeners.get(type) ?? []) fn({ data: JSON.stringify(data), lastEventId: id } as MessageEvent<string>)
  }
}

describe('useEstimateEvents with a retried estimate', () => {
  beforeEach(() => {
    fetchMock.mockReset()
    FakeEventSource.instances = []
    vi.stubGlobal('EventSource', FakeEventSource)
  })
  afterEach(() => vi.unstubAllGlobals())

  function mount() {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>
    return renderHook(() => useEstimateEvents('e1'), { wrapper })
  }

  it('keeps listening when a replayed `failed` was superseded by a retry', async () => {
    fetchMock.mockResolvedValue(running)
    const { result } = mount()
    await waitFor(() => expect(result.current.estimate?.status).toBe('running'))
    const es = FakeEventSource.instances[0]
    act(() => {
      es.emit('failed', { status: 'failed', error_code: 'dependency_unavailable' }, '5')
    })
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50))
    })
    expect(es.readyState).toBe(1)
    expect(result.current.mode).not.toBe('done')

    act(() => {
      es.emit('retried', { attempt: 1, previous_error_code: 'dependency_unavailable' }, '6')
    })
    // Still connected and still not finished once the retry has been announced.
    expect(es.readyState).toBe(1)
    expect(result.current.mode).not.toBe('done')
  })

  it('still stops at a `failed` the server confirms', async () => {
    fetchMock.mockResolvedValue(failed)
    const { result } = mount()
    await waitFor(() => expect(result.current.estimate?.status).toBe('failed'))
    const es = FakeEventSource.instances[0]
    act(() => {
      es.emit('failed', { status: 'failed' }, '5')
    })
    await waitFor(() => expect(es.readyState).toBe(2))
    expect(result.current.mode).toBe('done')
  })
})
