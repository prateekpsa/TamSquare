import { Bar, CartesianGrid, ComposedChart, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from 'recharts'
import type { EstimateResult } from '../../../api/types'
import { formatMoney } from '../../../lib/format'
import { cssColor } from '../../../theme/tokens'

type Row = { measure: string; span: [number, number]; base: number; r: EstimateResult }

// Numbers are converted to floats for drawing only; all labels use the exact strings.
export default function RangeChart({ results }: { results: EstimateResult[] }) {
  if (!results.length) return null
  const currency = results[0].currency
  const data: Row[] = results.map((r) => ({
    measure: r.measure,
    span: [Number(r.range.low), Number(r.range.high)],
    base: Number(r.range.base),
    r,
  }))
  const compact = (v: number) =>
    new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 }).format(v)
  return (
    <figure aria-labelledby="range-chart-h" className="rounded-lg border bg-white p-4">
      <figcaption id="range-chart-h" className="mb-2 text-sm font-semibold">
        Low to high range by measure ({currency}); dot marks the base case
      </figcaption>
      <div className="h-56" role="img" aria-label={results.map((r) => `${r.measure}: ${r.range.low} to ${r.range.high}, base ${r.range.base}`).join('; ')}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} layout="vertical" margin={{ left: 8, right: 24 }}>
            <CartesianGrid horizontal={false} stroke={cssColor('chart-grid')} />
            <XAxis type="number" tickFormatter={compact} stroke={cssColor('chart-axis')} fontSize={12} />
            <YAxis type="category" dataKey="measure" width={44} stroke={cssColor('chart-axis')} fontSize={12} />
            <Tooltip
              cursor={{ fill: cssColor('chart-cursor') }}
              content={({ active, payload }) => {
                const row = active && (payload?.[0]?.payload as Row | undefined)
                if (!row) return null
                const { range, currency: c } = row.r
                return (
                  <div className="rounded border bg-white p-2 text-xs shadow">
                    <p className="font-semibold">{row.measure}</p>
                    <p>Low {formatMoney(range.low, c)}</p>
                    <p>Base {formatMoney(range.base, c)}</p>
                    <p>High {formatMoney(range.high, c)}</p>
                  </div>
                )
              }}
            />
            <Bar dataKey="span" fill={cssColor('chart-range')} barSize={14} radius={4} isAnimationActive={false} />
            <Scatter dataKey="base" fill={cssColor('chart-base')} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </figure>
  )
}
