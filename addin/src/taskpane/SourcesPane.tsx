import { useEffect, useState } from "react";
import { ApiError } from "../api/errors";
import { getEstimateSources, getEstimateSummary } from "../api/estimates";
import type { EstimateSummary, SourceRow } from "../api/types";
import { webAppEstimateUrl } from "../config";
import { ExternalLink } from "./ExternalLink";
import { TIER_LABELS, formatDecimal } from "./format";

interface Props {
  estimateId: string | null;
  address: string | null;
  onConfirmCodes: (estimateId: string) => void;
}

type LoadState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "loaded"; summary: EstimateSummary; sources: SourceRow[] };

function describeError(error: unknown): string {
  return error instanceof ApiError ? `${error.message} (${error.code})` : "Could not load this estimate.";
}

export function TierBadge({ tier }: { tier: string }) {
  const label = TIER_LABELS[tier] ?? "Unknown tier";
  return (
    <span className={`tier tier-${tier.toLowerCase()}`} title={label} aria-label={`Tier ${tier}: ${label}`}>
      {tier}
    </span>
  );
}

/** Sources behind the selected cell (docs/build_plan.md Phase 4, task 3). */
export function SourcesPane({ estimateId, address, onConfirmCodes }: Props) {
  const [state, setState] = useState<LoadState>({ kind: "idle" });
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    if (!estimateId) {
      setState({ kind: "idle" });
      return;
    }
    let cancelled = false;
    setState({ kind: "loading" });
    (async () => {
      try {
        const summary = await getEstimateSummary(estimateId);
        const sources = summary.status === "completed" ? (await getEstimateSources(estimateId, 10)).results : [];
        if (!cancelled) setState({ kind: "loaded", summary, sources: sources ?? [] });
      } catch (error) {
        if (!cancelled) setState({ kind: "error", message: describeError(error) });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [estimateId, reloadToken]);

  return (
    <section aria-labelledby="sources-heading" className="card">
      <h2 id="sources-heading">Sources for the selected cell</h2>
      <p className="muted">
        {address ? `Selected: ${address}` : "Select a cell."}
        {estimateId ? "" : " Select a TAM.ESTIMATE, TAM.RANGE or TAM.SOURCE cell to see its sources."}
      </p>

      <div aria-live="polite" aria-busy={state.kind === "loading"}>
        {state.kind === "loading" && <p>Loading estimate…</p>}
        {state.kind === "error" && (
          <p role="alert" className="error">
            {state.message}
          </p>
        )}
      </div>

      {estimateId && state.kind !== "loading" && (
        <p className="row">
          <ExternalLink href={webAppEstimateUrl(estimateId)}>Open in the TamSquare web app</ExternalLink>
          <button type="button" className="link-button" onClick={() => setReloadToken((n) => n + 1)}>
            Reload
          </button>
        </p>
      )}

      {state.kind === "loaded" && (
        <>
          <p>
            Status: <strong>{state.summary.status.replace(/_/g, " ")}</strong>
          </p>
          {state.summary.status === "awaiting_confirmation" && (
            <button type="button" className="primary" onClick={() => onConfirmCodes(state.summary.id)}>
              Confirm industry codes
            </button>
          )}

          {state.summary.results?.length > 0 && (
            <table className="results">
              <caption>Results (range low, base, high)</caption>
              <thead>
                <tr>
                  <th scope="col">Measure</th>
                  <th scope="col">Low</th>
                  <th scope="col">Base</th>
                  <th scope="col">High</th>
                  <th scope="col">Grade</th>
                </tr>
              </thead>
              <tbody>
                {state.summary.results.map((r) => (
                  <tr key={r.measure}>
                    <th scope="row">
                      {r.measure}
                      {r.horizon_years ? ` (${r.horizon_years} y)` : ""}
                    </th>
                    <td>{formatDecimal(r.range.low)}</td>
                    <td>
                      {r.currency} {formatDecimal(r.range.base)}
                    </td>
                    <td>{formatDecimal(r.range.high)}</td>
                    <td>{r.grade}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {state.summary.status === "completed" && (
            <>
              <h3>Top sources</h3>
              {state.sources.length === 0 ? (
                <p className="muted">No sources returned.</p>
              ) : (
                <ul className="sources">
                  {state.sources.map((s) => (
                    <li key={s.fact_id}>
                      <div className="row">
                        <TierBadge tier={s.tier} />
                        <span className="source-label">{s.label}</span>
                      </div>
                      <div className="muted">
                        {s.currency ? `${s.currency} ` : ""}
                        {formatDecimal(s.value)}
                        {s.unit ? ` ${s.unit}` : ""}
                        {s.period ? ` · ${s.period}` : ""}
                        {s.geography ? ` · ${s.geography}` : ""}
                      </div>
                      <div>
                        <ExternalLink href={s.source_url} label={`${s.source_name}: open source for ${s.label}`}>
                          {s.source_name}
                        </ExternalLink>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}
