// Response shapes used by the add-in (docs/api_contracts.md §1, §4.1, §4.4, §4.6, §6 and the
// add-in auth contract). Statistical values are decimal strings; the add-in never does maths on them.

export type EstimateStatus =
  | "queued"
  | "parsing"
  | "awaiting_confirmation"
  | "running"
  | "completed"
  | "failed"
  | "cancelled";

export type Measure = "TAM" | "SAM" | "SOM";
export type Tier = "A" | "B" | "C" | "D";
export type Confidentiality = "public" | "internal" | "confidential";

export interface AddinUser {
  id: string;
  email: string;
  display_name: string;
  roles: string[];
  permissions: string[];
}

export interface TokenResponse {
  access: string;
  refresh: string;
  expires_in: number;
  user?: AddinUser;
}

export interface DecimalRange {
  low: string;
  base: string;
  high: string;
}

export interface EstimateResult {
  measure: Measure;
  range: DecimalRange;
  currency: string;
  grade: string;
  horizon_years?: number;
}

export interface CreateEstimateResponse {
  id: string;
  status: EstimateStatus;
  events_url: string;
}

export interface EstimateSummary {
  id: string;
  status: EstimateStatus;
  results: EstimateResult[];
  /** Not in the contract yet; read if the backend sends it for failed estimates. */
  error_code?: string;
}

export interface CodeMapping {
  id?: string;
  geography: string;
  system: string;
  code: string;
  title?: string;
  confidence?: string;
  is_niche: boolean;
  confirmed?: boolean;
}

export interface ConfirmMapping {
  geography: string;
  system: string;
  code: string;
  is_niche: boolean;
}

export interface TaxonomyCode {
  system: string;
  code: string;
  title: string;
  level?: number;
  score?: string;
}

export interface SourceRow {
  fact_id: string;
  label: string;
  value: string;
  unit: string | null;
  currency: string | null;
  period: string | null;
  geography: string | null;
  tier: Tier;
  source_name: string;
  source_url: string | null;
}

export interface ResultsEnvelope<T> {
  results: T[];
  next_cursor?: string | null;
  previous_cursor?: string | null;
}

export interface ErrorEnvelope {
  error: {
    code: string;
    message: string;
    details?: unknown;
    request_id?: string;
  };
}
