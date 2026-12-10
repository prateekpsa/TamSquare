import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../../src/app/App'
import { json, mockFetch } from './helpers'

describe('App', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('sends a signed-out user to the sign-in page', async () => {
    document.cookie = 'csrftoken=tok; path=/'
    mockFetch(() => json(401, { error: { code: 'not_authenticated', message: 'No session' } }))
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Sign in to TamSquare' })).toBeInTheDocument()
  })
})
