// Fetch wrapper (security.md §4.1–4.2, api_contracts.md §1.2): cookies, CSRF header,
// error envelope → ApiError, one refresh-and-retry on 401.

const BASE = `${import.meta.env.VITE_API_BASE_URL ?? ''}/api/v1`

export class ApiError extends Error {
  status: number
  code: string
  details: unknown
  requestId?: string

  constructor(status: number, code: string, message: string, details?: unknown, requestId?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details ?? null
    this.requestId = requestId
  }
}

export interface ApiFetchOptions {
  method?: string
  body?: unknown
  headers?: Record<string, string>
  ifMatch?: string
  signal?: AbortSignal
}

export function apiUrl(path: string): string {
  return `${BASE}${path.startsWith('/') ? path : `/${path}`}`
}

const SAFE = new Set(['GET', 'HEAD', 'OPTIONS'])
// Auth endpoints never trigger refresh; none of /auth/* redirects (AuthProvider decides).
const NO_REFRESH = ['/auth/login', '/auth/refresh', '/auth/logout', '/auth/csrf']

export function readCookie(name: string): string | null {
  const m = document.cookie.match(new RegExp(`(?:^|;\\s*)${name}=([^;]*)`))
  return m ? decodeURIComponent(m[1]) : null
}

let csrfPromise: Promise<void> | null = null
async function ensureCsrf(): Promise<string | null> {
  if (!readCookie('csrftoken')) {
    csrfPromise ??= fetch(apiUrl('/auth/csrf'), { credentials: 'include' }).then(
      () => undefined,
      () => undefined,
    )
    await csrfPromise
    csrfPromise = null
  }
  return readCookie('csrftoken')
}

let refreshPromise: Promise<boolean> | null = null
function refreshSession(): Promise<boolean> {
  refreshPromise ??= (async () => {
    try {
      const token = await ensureCsrf()
      const res = await fetch(apiUrl('/auth/refresh'), {
        method: 'POST',
        credentials: 'include',
        headers: token ? { 'X-CSRFToken': token } : {},
      })
      return res.ok
    } catch {
      return false
    } finally {
      refreshPromise = null
    }
  })()
  return refreshPromise
}

function redirectToLogin() {
  if (window.location.pathname === '/login') return
  const next = encodeURIComponent(window.location.pathname + window.location.search)
  window.location.assign(`/login?next=${next}&reason=expired`)
}

async function toApiError(res: Response): Promise<ApiError> {
  const requestId = res.headers.get('X-Request-ID') ?? undefined
  try {
    const body = (await res.json()) as {
      error?: { code?: string; message?: string; details?: unknown; request_id?: string }
    }
    if (body?.error) {
      const e = body.error
      return new ApiError(
        res.status,
        e.code ?? 'http_error',
        e.message ?? `Request failed (${res.status}).`,
        e.details,
        e.request_id ?? requestId,
      )
    }
  } catch {
    // Non-JSON body (e.g. proxy error page).
  }
  return new ApiError(res.status, 'http_error', `Request failed (${res.status}).`, null, requestId)
}

export async function apiFetch<T>(path: string, opts: ApiFetchOptions = {}): Promise<T> {
  const method = (opts.method ?? 'GET').toUpperCase()
  const send = async (): Promise<Response> => {
    const headers: Record<string, string> = { Accept: 'application/json', ...opts.headers }
    if (opts.body !== undefined) headers['Content-Type'] = 'application/json'
    if (opts.ifMatch) headers['If-Match'] = opts.ifMatch
    if (!SAFE.has(method)) {
      const token = await ensureCsrf()
      if (token) headers['X-CSRFToken'] = token
    }
    return fetch(apiUrl(path), {
      method,
      headers,
      credentials: 'include',
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
      signal: opts.signal,
    })
  }

  let res = await send()
  if (res.status === 401 && !NO_REFRESH.some((p) => path.startsWith(p))) {
    if (await refreshSession()) res = await send()
    if (res.status === 401 && !path.startsWith('/auth/')) redirectToLogin()
  }
  if (!res.ok) throw await toApiError(res)
  if (res.status === 204 || res.headers.get('Content-Length') === '0') return undefined as T
  const text = await res.text()
  return (text ? JSON.parse(text) : undefined) as T
}

/** Message for a toast or inline error, from any thrown value. */
export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message
  if (err instanceof Error) return err.message
  return 'Something went wrong.'
}
