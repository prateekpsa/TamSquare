import { describe, expect, it } from 'vitest'
import { positionInRange } from '../../src/lib/decimal'
import { formatDuration, formatMoney, formatRange } from '../../src/lib/format'
import { summariseDetail } from '../../src/features/estimates/components/steps'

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

describe('format helpers added for the detail page', () => {
  it('formats durations', () => {
    expect(formatDuration(45_000)).toBe('45s')
    expect(formatDuration(192_000)).toBe('3m 12s')
    expect(formatDuration(3_900_000)).toBe('1h 05m')
  })
  it('places a value within its range, clamped, without width handled', () => {
    expect(positionInRange('150', '100', '200')).toBe(0.5)
    expect(positionInRange('50', '100', '200')).toBe(0)
    expect(positionInRange('1', '5', '5')).toBe(0.5)
  })
  it('summarises step detail: grouped counts, lists, and failure text without a key prefix', () => {
    expect(summariseDetail({ facts: 1240, methods: 2 })).toBe('facts: 1,240 · methods: 2')
    expect(summariseDetail({ sources: ['census_cbp', 'bea', 'mospi', 'a', 'b'] })).toBe('sources: census_cbp, bea, mospi, a +1 more')
    expect(summariseDetail({ message: 'No matching series.' })).toBe('No matching series.')
    expect(summariseDetail(null)).toBe('')
  })
})
