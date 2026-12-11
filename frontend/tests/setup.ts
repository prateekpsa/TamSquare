import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// Vitest runs without globals, so Testing Library cannot register cleanup itself.
afterEach(cleanup)

// jsdom lacks these browser APIs; Radix (select, checkbox, dialogs) and Recharts call them.
const proto = window.HTMLElement.prototype as unknown as Record<string, unknown>
proto.hasPointerCapture ??= () => false
proto.releasePointerCapture ??= () => {}
proto.scrollIntoView ??= () => {}
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
} as unknown as typeof ResizeObserver
