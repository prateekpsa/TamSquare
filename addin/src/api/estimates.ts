// Typed endpoint calls used by the custom functions and the task pane.

import { api } from "./client";
import type {
  CodeMapping,
  Confidentiality,
  ConfirmMapping,
  CreateEstimateResponse,
  EstimateSummary,
  ResultsEnvelope,
  SourceRow,
  TaxonomyCode,
} from "./types";

const id = (estimateId: string) => encodeURIComponent(estimateId);

export function createEstimate(
  question: string,
  idempotencyKey: string,
  confidentiality: Confidentiality = "internal",
): Promise<CreateEstimateResponse> {
  return api.post<CreateEstimateResponse>(
    "/estimates",
    { question, confidentiality },
    { headers: { "Idempotency-Key": idempotencyKey } },
  );
}

export function getEstimateSummary(estimateId: string): Promise<EstimateSummary> {
  return api.get<EstimateSummary>(`/estimates/${id(estimateId)}/summary`);
}

export function getCodeMappings(estimateId: string): Promise<ResultsEnvelope<CodeMapping>> {
  return api.get<ResultsEnvelope<CodeMapping>>(`/estimates/${id(estimateId)}/code-mappings`);
}

export function confirmCodeMappings(estimateId: string, mappings: ConfirmMapping[]): Promise<unknown> {
  return api.post<unknown>(`/estimates/${id(estimateId)}/code-mappings/confirm`, { mappings });
}

export function searchCodes(q: string, system?: string): Promise<ResultsEnvelope<TaxonomyCode>> {
  return api.get<ResultsEnvelope<TaxonomyCode>>("/taxonomy/codes/search", { query: { q, system, limit: 10 } });
}

export function getEstimateSources(estimateId: string, limit = 10): Promise<ResultsEnvelope<SourceRow>> {
  return api.get<ResultsEnvelope<SourceRow>>(`/estimates/${id(estimateId)}/sources`, { query: { limit } });
}
