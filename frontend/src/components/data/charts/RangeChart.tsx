import { useSyncExternalStore } from 'react'
import { Bar, ComposedChart, LabelList, Legend, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from 'recharts'
import type { EstimateResult } from '../../../api/types'
import { compactNumber } from '../../../lib/decimal'
import { formatMoney } from '../../../lib/format'
import { cssColor } from '../../../theme/tokens'
import { Table, TBody, Td, Th, THead, Tr } from '../../ui'

type Row = { measure: string; span: [number, number]; base: number; r: EstimateResult }

const legendText = (value: string) => <span className="text-xs text-fg-muted">{value}</span>

const NARROW = '(max-width: 639px)'
function useNarrow(): boolean {
  return useSyncExternalStore(
    (cb) => {
      const mq = typeof window.matchMedia === 'function' ? window.matchMedia(NARROW) : null
      mq?.addEventListener('change', cb)
      return () => mq?.removeEventListener('change', cb)
    },
    () => (typeof window.matchMedia === 'function' ? window.matchMedia(NARROW).matches : false),
    () => false,
  )
}

/** Round tick positions from 0 to just past `max × 1.25` (head-room for the bar labels), in half-decades. */
function niceTicks(max: number, count: number): number[] {
  if (!(max > 0)) return [0, 1]
  const raw = max * 1.25
  const mag = 10 ** Math.floor(Math.log10(raw))
  let step = mag / 2
  while (raw / step > count) step *= step === mag / 2 ? 2 : step === mag ? 2.5 : 2
  const out: number[] = []
  for (let v = 0; v < raw + step; v += step) out.push(Math.round(v * 1e6) / 1e6)
  return out
}

/**
 * Low–high bar per measure with a dot at the base case. Brand chart rules: only the
 * horizontal value axis, no gridlines, legend on the right (below the plot on phones),
 * colours from tokens. The base value is written next to each bar, because a small measure
 * such as SOM is far too short to carry a label inside it. A table below repeats the figures.
 * Numbers become floats for drawing only; every label uses the exact strings.
 */
export default function RangeChart({ results }: { results: EstimateResult[] }) {
  const narrow = useNarrow()
  if (!results.length) return null
  const currency = results[0].currency
  const data: Row[] = results.map((r) => ({
    measure: r.measure,
    span: [Number(r.range.low), Number(r.range.high)],
    base: Number(r.range.base),
    r,
  }))
  // Same K/M/B suffixes as the cards; the browser locale (e.g. en-IN → "20L") is not used.
  const compact = (v: number) => compactNumber(String(v))
  const ticks = niceTicks(Math.max(...data.map((d) => d.span[1])), narrow ? 4 : 6)
  return (
    <figure aria-labelledby="range-chart-h" className="rounded-lg border border-border bg-surface p-4 shadow-xs">
      <figcaption id="range-chart-h" className="mb-2 font-heading text-sm font-semibold text-fg-heading">
        Low to high range by measure ({currency}); dot marks the base case
      </figcaption>
      <div
        className={narrow ? 'h-64' : 'h-56'}
        role="img"
        aria-label={results
          .map((r) => `${r.measure}: ${formatMoney(r.range.low, r.currency)} to ${formatMoney(r.range.high, r.currency)}, base ${formatMoney(r.range.base, r.currency)}`)
          .join('; ')}
      >
        <ResponsiveContainer width="100%" height="100%">
          {/* accessibilityLayer off: the wrapper's role="img" label is the accessible version. */}
          <ComposedChart data={data} layout="vertical" margin={{ left: 8, right: 8 }} accessibilityLayer={false}>
            {/* Head-room past the longest bar so its label fits. */}
            <XAxis
              type="number"
              domain={[0, ticks[ticks.length - 1]]}
              ticks={ticks}
              tickFormatter={compact}
              stroke={cssColor('chart-axis')}
              tickLine={false}
              fontSize={12}
            />
            <YAxis type="category" dataKey="measure" width={44} axisLine={false} tickLine={false} stroke={cssColor('chart-axis')} fontSize={12} />
            {narrow ? (
              <Legend layout="horizontal" align="center" verticalAlign="bottom" iconSize={10} formatter={legendText} />
            ) : (
              <Legend layout="vertical" align="right" verticalAlign="middle" iconSize={10} formatter={legendText} />
            )}
            <Tooltip
              cursor={{ fill: cssColor('chart-cursor') }}
              content={({ active, payload }) => {
                const row = active && (payload?.[0]?.payload as Row | undefined)
                if (!row) return null
                const { range, currency: c } = row.r
                return (
                  <div className="rounded-sm border border-border bg-surface p-2 text-xs text-fg shadow-sm">
                    <p className="font-semibold">{row.measure}</p>
                    <p>Low {formatMoney(range.low, c)}</p>
                    <p>Base {formatMoney(range.base, c)}</p>
                    <p>High {formatMoney(range.high, c)}</p>
                  </div>
                )
              }}
            />
            <Bar name="Low to high" dataKey="span" fill={cssColor('chart-range')} barSize={14} radius={4} isAnimationActive={false}>
              <LabelList
                dataKey="span"
                content={(p) => {
                  const { x, y, width, height, index } = p as { x: number; y: number; width: number; height: number; index: number }
                  const row = data[index]
                  if (!row) return null
                  return (
                    <text x={x + width + 10} y={y + height / 2} dominantBaseline="central" className="fill-fg text-xs font-semibold">
                      {compact(row.base)}
                    </text>
                  )
                }}
              />
            </Bar>
            <Scatter name="Base case" dataKey="base" fill={cssColor('chart-base')} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <details className="mt-3 text-sm">
        <summary className="inline-flex cursor-pointer items-center gap-1 rounded-sm text-link underline-offset-2 hover:underline">
          Show the figures as a table
        </summary>
        <div className="mt-2">
          <Table caption={`Low, base and high values by measure (${currency})`} captionHidden>
            <THead>
              <tr>
                <Th>Measure</Th>
                <Th numeric>Low</Th>
                <Th numeric>Base</Th>
                <Th numeric>High</Th>
              </tr>
            </THead>
            <TBody>
              {results.map((r) => (
                <Tr key={r.measure}>
                  <Td className="font-medium">{r.measure}</Td>
                  <Td numeric>{formatMoney(r.range.low, r.currency)}</Td>
                  <Td numeric>{formatMoney(r.range.base, r.currency)}</Td>
                  <Td numeric>{formatMoney(r.range.high, r.currency)}</Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        </div>
      </details>
    </figure>
  )
}
