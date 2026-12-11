// Hand-written from docs/api_contracts.md. Statistical values are decimal strings.

export interface Range {
  low: string
  base: string
  high: string
}

export interface ListEnvelope<T> {
  results: T[]
  next_cursor: string | null
  previous_cursor: string | null
}

export interface Me {
  id: string
  email: string
  display_name: string
  roles: string[]
  permissions: string[]
}

export type EstimateStatus =
  | 'queued'
  | 'parsing'
  | 'awaiting_confirmation'
  | 'running'
  | 'completed'
  | 'failed'
  | 'cancelled'
export const TERMINAL_STATUSES: EstimateStatus[] = ['completed', 'failed', 'cancelled']

export type Confidentiality = 'public' | 'internal' | 'confidential'
export type Measure = 'TAM' | 'SAM' | 'SOM'
export type Grade = 'A' | 'B' | 'C' | 'D' | 'E' | string
export type Tier = 'A' | 'B' | 'C' | 'D' | string

export interface MarketSpec {
  product: string
  buyer_type: 'b2b' | 'b2c' | 'b2g'
  buyer_description: string
  geographies: string[]
  target_year: number
  currency: string
  value_basis: 'annual_revenue' | 'annual_units'
  sam_segments: SamSegment[]
  som: { horizon_years: number }
}

export type SamDimension = 'geography' | 'size_class' | 'industry_code' | 'channel' | 'custom'
export interface SamSegment {
  dimension: SamDimension | (string & {})
  values: string[]
}

export interface UserRef {
  id: string
  display_name: string
}

export interface EstimateListItem {
  id: string
  question: string
  status: EstimateStatus
  confidentiality: Confidentiality
  current_revision: number | null
  headline: { measure: Measure; base: string; currency: string; grade: Grade } | null
  created_by: UserRef
  created_at: string
  completed_at: string | null
}

export interface EstimateStep {
  step: string
  status: 'pending' | 'running' | 'succeeded' | 'failed' | 'skipped' | string
  started_at: string | null
  finished_at: string | null
  detail: Record<string, unknown> | null
}

export interface EstimateResult {
  measure: Measure
  range: Range
  currency: string
  grade: Grade
  divergence_flag?: boolean
  divergence_driver?: string | null
  horizon_years?: number
}

export interface PublishedComparison {
  fact_id: string
  /** Null for a figure that is not linked to a published report. */
  publisher: string | null
  title: string | null
  value: string
  currency: string
  tier: Tier
  /** The API does not assess scope yet and sends null. */
  scope_match: 'full' | 'partial' | 'none' | string | null
}

export interface Estimate {
  id: string
  question: string
  spec: MarketSpec | null
  status: EstimateStatus
  confidentiality: Confidentiality
  current_revision: number | null
  /** Set when status is failed (or cancelled with a reason). */
  error_code?: string | null
  /** Retries used so far, and the cap (POST /estimates/{id}/retry). */
  retry_count?: number
  max_retries?: number
  steps: EstimateStep[]
  results: EstimateResult[]
  narrative: { html: string; stale: boolean } | null
  published_comparisons: PublishedComparison[]
  created_by?: UserRef
  created_at?: string
  completed_at?: string | null
}

export interface EstimateCreated {
  id: string
  status: EstimateStatus
  events_url: string
  created_at: string
}

export interface CodeMapping {
  id: string
  geography: string
  system: string
  code: string
  title: string
  confidence: string
  is_niche: boolean
  niche_share_assumption_id?: string | null
  proposed_by?: string
  confirmed: boolean
  /** Why the code was proposed: set by the code mapper; null for a code a user added. */
  role?: 'buyer' | 'seller' | null
  stage?: string | null
  counted?: boolean | null
  why?: string
}

export interface TaxonomyCode {
  system: string
  code: string
  title: string
  level: number
  score: string
}

export interface Assumption {
  id: string
  key: string
  label: string
  unit: string
  /** Set for money assumptions. */
  currency?: string | null
  range: Range
  rationale: string
  origin: 'agent' | 'user' | 'template' | string
  version: number
  supporting_fact_ids: string[]
}

export type MethodInput =
  | { role: string; kind: 'fact'; id: string; label: string; value: string; tier: Tier }
  | { role: string; kind: 'assumption'; id: string; label: string; range: Range; version: number }
  | { role: string; kind: 'node'; id: string; label: string; node?: CalcNode; truncated?: boolean }

export interface CalcNode {
  node_id: string
  label: string
  expression: string
  range: Range
  inputs: MethodInput[]
  truncated?: boolean
}

export interface MethodTree {
  revision: number
  measures: {
    measure: Measure
    methods: {
      method: string
      formula_id: string
      status: string
      range: Range | null
      weight: string
      grade: Grade
      root: CalcNode | null
    }[]
  }[]
}

export interface Fact {
  id: string
  label: string
  value: string
  unit: string
  currency: string | null
  period: { label: string; start: string; end: string }
  geography: string
  industry_code: { system: string; code: string; title: string } | null
  tier: Tier
  source: {
    slug: string
    name: string
    publisher: string
    licence_name: string
    attribution_text: string
  }
  dataset: { external_id: string; title: string } | null
  series_id: string | null
  source_url: string | null
  /** Source-specific citation, built server-side (includes any required attribution notice). */
  citation?: { text: string; url: string } | null
  extraction: { method: string; path: string | null; quote: string | null; page_ref: string | null }
  release_date: string | null
  retrieved_at: string
  snapshot: { id: string; content_sha256: string; retrieved_at: string } | null
  report: unknown
  status: string
}

// --- Server-Sent Events (§4.5) ---
export type EstimateEvent =
  | { type: 'status_changed'; id?: string; data: { status: EstimateStatus; [k: string]: unknown } }
  | { type: 'step_started'; id?: string; data: { step: string; attempt?: number } }
  | {
      type: 'step_completed' | 'step_failed'
      id?: string
      data: { step: string; status: string; detail?: Record<string, unknown> }
    }
  | { type: 'codes_proposed'; id?: string; data: { mappings_url: string } }
  | { type: 'results_ready' | 'narrative_ready'; id?: string; data: { revision?: number } }
  | { type: 'completed' | 'failed'; id?: string; data: Record<string, unknown> }
  | { type: 'retried'; id?: string; data: { attempt?: number; previous_error_code?: string | null } }
  | { type: 'heartbeat'; id?: string; data: Record<string, unknown> }

export type EstimateEventType = EstimateEvent['type']
export const ESTIMATE_EVENT_TYPES: EstimateEventType[] = [
  'status_changed',
  'step_started',
  'step_completed',
  'step_failed',
  'codes_proposed',
  'results_ready',
  'narrative_ready',
  'completed',
  'failed',
  'retried',
  'heartbeat',
]
