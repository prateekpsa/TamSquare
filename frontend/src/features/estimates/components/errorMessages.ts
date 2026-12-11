import type { EstimateStep } from '../../../api/types'

const MESSAGES: Record<string, string> = {
  unprocessable_question:
    "This question couldn't be turned into a market definition. Rephrase it as a market-sizing question (product, buyer, geography).",
  insufficient_data: "There wasn't enough reliable evidence to set a central value.",
  dependency_unavailable: 'A service the estimate depends on (the language model or a data source) was unavailable.',
  internal_error: 'Something went wrong on our side.',
}

const GENERIC = 'The estimate stopped before it could finish.'

/** Plain-language reason for a failed run, from the server's `error_code`. */
export function errorMessage(code: string | null | undefined): string {
  return (code && MESSAGES[code]) || GENERIC
}

/** The `message` or `reason` a failed step reported, if it is a short string. */
export function failedStepReason(steps: EstimateStep[] | null | undefined): string | null {
  const failed = steps?.find((s) => s.status === 'failed')
  const d = failed?.detail
  if (!d) return null
  const text = typeof d.message === 'string' ? d.message : typeof d.reason === 'string' ? d.reason : null
  return text?.trim() || null
}
