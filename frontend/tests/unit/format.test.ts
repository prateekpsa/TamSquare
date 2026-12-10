import { describe, expect, it } from 'vitest'
import { formatMoney, formatRange } from '../../src/lib/format'

describe('format', () => {
  it('formats compact money without float maths', () => {
    expect(formatMoney('158600000.000000', 'USD')).toBe('USD 158.6M')
    expect(formatMoney('412000000.000000', 'USD')).toBe('USD 412M')
    expect(formatMoney('1250000000', 'INR')).toBe('INR 1.3B')
    expect(formatMoney('950', 'USD')).toBe('USD 950')
    expect(formatMoney('oops', 'USD')).toBe('—')
  })
  it('formats ranges', () => {
    expect(formatRange({ low: '318000000', base: '412000000', high: '530000000' }, 'USD')).toBe('USD 412M (318M–530M)')
  })
})
