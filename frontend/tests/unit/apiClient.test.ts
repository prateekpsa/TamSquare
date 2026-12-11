import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, apiFetch, apiUrl } from '../../src/api/client'
import { json, mockFetch } from './helpers'

const clearCookies = () =>
  document.cookie.split(';').forEach((c) => {
    document.cookie = `${c.split('=')[0].trim()}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`
  })

describe('apiFetch', () => {
  beforeEach(clearCookies)
  afterEach(() => {
    vi.unstubAllGlobals()
    clearCookies()
  })

  it('builds /api/v1 URLs', () => {
    expect(apiUrl('/estimates/1')).toBe('/api/v1/estimates/1')
  })

  it('fetches the CSRF cookie first and sends X-CSRFToken on unsafe methods', async () => {
    const fetch = mockFetch((method, url) => {
      if (url.endsWith('/auth/csrf')) {
        document.cookie = 'csrftoken=tok123; path=/'
        return new Response(null, { status: 204 })
      }
      return json(202, { id: 'e1' })
    })
    const out = await apiFetch<{ id: string }>('/estimates', { method: 'POST', body: { question: 'x' } })
    expect(out.id).toBe('e1')
    expect(fetch.mock.calls[0][0]).toBe('/api/v1/auth/csrf')
    const init = fetch.mock.calls[1][1] as RequestInit
    expect((init.headers as Record<string, string>)['X-CSRFToken']).toBe('tok123')
    expect(init.credentials).toBe('include')
    expect(init.body).toBe('{"question":"x"}')
  })

  it('does not send a CSRF header on GET', async () => {
    document.cookie = 'csrftoken=tok; path=/'
    const fetch = mockFetch(() => json(200, { ok: true }))
    await apiFetch('/estimates')
    expect((fetch.mock.calls[0][1]!.headers as Record<string, string>)['X-CSRFToken']).toBeUndefined()
  })

  it('refreshes once on 401 and retries', async () => {
    document.cookie = 'csrftoken=tok; path=/'
    let calls = 0
    const fetch = mockFetch((method, url) => {
      if (url.endsWith('/auth/refresh')) return new Response(null, { status: 204 })
      calls += 1
      return calls === 1 ? json(401, { error: { code: 'not_authenticated', message: 'x' } }) : json(200, { id: 'ok' })
    })
    await expect(apiFetch('/estimates/1')).resolves.toEqual({ id: 'ok' })
    expect(fetch.mock.calls.map((c) => c[0])).toEqual([
      '/api/v1/estimates/1',
      '/api/v1/auth/refresh',
      '/api/v1/estimates/1',
    ])
  })

  it('redirects to /login when refresh fails', async () => {
    document.cookie = 'csrftoken=tok; path=/'
    const assign = vi.fn()
    vi.stubGlobal('location', { ...window.location, pathname: '/estimates/1', search: '', assign })
    mockFetch(() => json(401, { error: { code: 'not_authenticated', message: 'Expired' } }))
    await expect(apiFetch('/estimates/1')).rejects.toBeInstanceOf(ApiError)
    expect(assign).toHaveBeenCalledWith('/login?next=%2Festimates%2F1&reason=expired')
  })

  it('parses the error envelope into ApiError', async () => {
    mockFetch(() =>
      json(400, {
        error: {
          code: 'validation_error',
          message: 'Some fields are invalid.',
          details: { question: ['Too short'] },
          request_id: 'req-1',
        },
      }),
    )
    const err = (await apiFetch('/estimates').catch((e) => e)) as ApiError
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({
      status: 400,
      code: 'validation_error',
      message: 'Some fields are invalid.',
      details: { question: ['Too short'] },
      requestId: 'req-1',
    })
  })

  it('returns undefined for 204', async () => {
    document.cookie = 'csrftoken=tok; path=/'
    mockFetch(() => new Response(null, { status: 204 }))
    await expect(apiFetch('/auth/logout', { method: 'POST' })).resolves.toBeUndefined()
  })
})
