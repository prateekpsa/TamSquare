import type { EstimateStep } from '../../../api/types'
import { formatNumber } from '../../../lib/decimal'

/** The ten pipeline steps, in run order. */
export const STEPS: [string, string][] = [
  ['parse_question', 'Understand the question'],
  ['map_codes', 'Propose industry codes'],
  ['await_confirmation', 'Confirm codes'],
  ['plan_methods', 'Plan methods'],
  ['fetch_official', 'Fetch official statistics'],
  ['gather_evidence', 'Gather supporting evidence'],
  ['propose_assumptions', 'Propose assumptions'],
  ['calculate', 'Calculate'],
  ['triangulate_and_grade', 'Triangulate and grade'],
  ['write_report', 'Write report'],
]

/** One line on what each step does (architecture.md §pipeline), shown under the running step. */
const HINTS: Record<string, string> = {
  parse_question: 'Turning your question into a market definition.',
  map_codes: 'Matching the market to industry classification codes.',
  await_confirmation: 'Waiting for you to confirm the industry codes.',
  plan_methods: 'Choosing how to size the market.',
  fetch_official: 'Pulling figures from official statistics sources.',
  gather_evidence: 'Finding prices, adoption rates and published estimates, each with a quote.',
  propose_assumptions: 'Proposing assumptions where the data has gaps.',
  calculate: 'Running the calculations for each method.',
  triangulate_and_grade: 'Comparing methods and grading the result.',
  write_report: 'Writing the report.',
}
export const stepHint = (name: string): string | undefined => HINTS[name]

export const stepLabel = (name: string) => STEPS.find(([n]) => n === name)?.[1] ?? name.replace(/_/g, ' ')

const MAX_LIST = 4

/** A step's `message` or `reason`: a sentence in its own right, shown without a "key:" prefix. */
const isFreeText = (k: string) => k === 'message' || k === 'reason'

/**
 * One line from a step's detail: counts, short strings and short lists of strings (never raw objects).
 * A failed step's `message` / `reason` reads as a plain sentence; counts are grouped ("facts: 1,240").
 */
export function summariseDetail(detail: EstimateStep['detail']): string {
  if (!detail) return ''
  const parts: string[] = []
  for (const [k, v] of Object.entries(detail)) {
    const key = k.replace(/_/g, ' ')
    if (typeof v === 'number') parts.push(`${key}: ${formatNumber(String(v), Number.isInteger(v) ? 0 : 2)}`)
    else if (typeof v === 'string' && isFreeText(k) && v.trim() && v.length <= 200) parts.push(v.trim())
    else if (typeof v === 'string' && v.length < 80) parts.push(`${key}: ${v}`)
    else if (Array.isArray(v) && v.length && v.every((x) => typeof x === 'string' && x.length < 40)) {
      const shown = (v as string[]).slice(0, MAX_LIST).join(', ')
      parts.push(`${key}: ${shown}${v.length > MAX_LIST ? ` +${v.length - MAX_LIST} more` : ''}`)
    }
  }
  return parts.join(' · ')
}

/** "3:42", or "1:03:42" past an hour. */
export function formatElapsed(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000))
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = String(total % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`
}
