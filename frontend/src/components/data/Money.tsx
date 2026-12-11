import { formatNumber } from '../../lib/decimal'
import { formatMoney, formatRange } from '../../lib/format'
import { cn } from '../ui/cn'

/**
 * A money amount from a decimal string: "USD 158.6M", with the full figure on hover.
 * Never converts to a float. `currency` is shown as given (USD, INR …).
 */
export function Money({
  value,
  currency,
  label,
  className,
}: {
  value: string
  currency: string
  /** Prefix read as part of the same text, e.g. "TAM" → "TAM USD 158.6M". */
  label?: string
  className?: string
}) {
  const prefix = label ? `${label} ` : ''
  return (
    <span data-numeric title={`${prefix}${currency} ${formatNumber(value)}`} className={cn('whitespace-nowrap', className)}>
      {prefix + formatMoney(value, currency)}
    </span>
  )
}

/** "USD 412M (318M–530M)": base emphasised, low–high muted. */
export function RangeValue({
  range,
  currency,
  className,
}: {
  range: { low: string; base: string; high: string }
  currency: string
  className?: string
}) {
  const full = formatRange(range, currency)
  const muted = full.slice(full.indexOf('('))
  return (
    <span data-numeric className={cn('whitespace-nowrap', className)}>
      <Money value={range.base} currency={currency} className="font-semibold" /> <span className="text-fg-muted">{muted}</span>
    </span>
  )
}
