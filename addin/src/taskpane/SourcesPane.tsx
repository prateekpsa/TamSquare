import { useEffect, useState } from "react";
import { getEstimateSources, getEstimateSummary } from "../api/estimates";
import type { EstimateResult, EstimateSummary, SourceRow } from "../api/types";
import { POLL_INTERVAL_MS, webAppEstimateUrl } from "../config";
import { describeError } from "./errors";
import { ExternalLink } from "./ExternalLink";
import {
  TIER_LABELS,
  failureReason,
  formatDecimal,
  formatSourceValue,
  isInProgress,
  statusText,
  statusTone,
} from "./format";

interface Props {
  estimateId: string | null;
  address: string | null;
  onConfirmCodes: (estimateId: string) => void;
}

interface Loaded {
  summary: EstimateSummary;
  sources: SourceRow[];
}

type LoadState =
  | { kind: "idle" }
  /** `previous` is the last result for the same estimate, shown dimmed while it reloads. */
  | { kind: "loading"; forId: string; previous?: Loaded }
  | { kind: "error"; message: string }
  | { kind: "loaded"; forId: string; data: Loaded };

async function fetchEstimate(estimateId: string): Promise<Loaded> {
  const summary = await getEstimateSummary(estimateId);
  const sources = summary.status === "completed" ? (await getEstimateSources(estimateId, 10)).results : [];
  return { summary, sources: sources ?? [] };
}

export function TierBadge({ tier }: { tier: string }) {
  const label = TIER_LABELS[tier] ?? "Unknown tier";
  const known = tier in TIER_LABELS;
  return (
    <span
      role="img"
      className={`tier ${known ? `tier-${tier.toLowerCase()}` : "tier-unknown"}`}
      title={`Tier ${tier}: ${label}`}
      aria-label={`Tier ${tier}: ${label}`}
    >
      {tier}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  return (
    <span className={`status status-${statusTone(status)}`}>
      <span className="status-dot" aria-hidden="true" />
      <span className="visually-hidden">Status: </span>
      <span className="status-text">{statusText(status)}</span>
    </span>
  );
}

function Skeleton() {
  return (
    <div className="skeleton" aria-hidden="true">
      <span className="skeleton-bar skeleton-short" />
      <span className="skeleton-bar skeleton-tall" />
      <span className="skeleton-bar skeleton-long" />
      <span className="skeleton-bar skeleton-medium" />
    </div>
  );
}

const PROGRESS_TEXT: Record<string, string> = {
  queued: "The estimate is queued.",
  parsing: "The estimate is reading the question.",
  running: "The estimate is running.",
};

function StateCallout({ summary, onConfirmCodes }: { summary: EstimateSummary; onConfirmCodes: (id: string) => void }) {
  if (isInProgress(summary.status)) {
    return (
      <div className="callout callout-info callout-progress">
        <p>
          {PROGRESS_TEXT[summary.status] ?? "The estimate is in progress."} This pane checks again every{" "}
          {Math.round(POLL_INTERVAL_MS / 1000)} seconds.
        </p>
      </div>
    );
  }
  if (summary.status === "awaiting_confirmation") {
    return (
      <div className="callout callout-warning">
        <p>Industry codes need your confirmation before this estimate can run.</p>
        <button
          type="button"
          className="primary"
          data-return-focus="sources-confirm"
          onClick={() => onConfirmCodes(summary.id)}
        >
          Confirm industry codes
        </button>
      </div>
    );
  }
  if (summary.status === "failed") {
    return (
      <div className="callout callout-danger">
        <p className="callout-title">This estimate did not finish</p>
        <p>{failureReason(summary.error_code)} You can retry it from the web app.</p>
      </div>
    );
  }
  if (summary.status === "cancelled") {
    return (
      <div className="callout callout-neutral">
        <p>This estimate was cancelled.</p>
      </div>
    );
  }
  return null;
}

function ResultsTable({ results }: { results: EstimateResult[] }) {
  // Real table semantics (caption, column and row headers) with explicit roles, because the
  // stylesheet lays each row out as a block so it fits a 300px pane.
  return (
    <table className="results" role="table" aria-labelledby="results-caption">
      <caption id="results-caption">
        Results <span className="visually-hidden">(range low, base, high)</span>
      </caption>
      <thead role="rowgroup">
        <tr role="row">
          <th scope="col" role="columnheader">
            Measure
          </th>
          <th scope="col" role="columnheader">
            Low
          </th>
          <th scope="col" role="columnheader">
            Base
          </th>
          <th scope="col" role="columnheader">
            High
          </th>
          <th scope="col" role="columnheader">
            Grade
          </th>
        </tr>
      </thead>
      <tbody role="rowgroup">
        {results.map((r) => (
          <tr role="row" key={`${r.measure}-${r.horizon_years ?? 0}`}>
            <th scope="row" role="rowheader" className="result-measure">
              {r.measure}
              {r.horizon_years ? ` (${r.horizon_years} y)` : ""}
            </th>
            <td role="cell" className="result-low">
              {formatDecimal(r.range.low)}
            </td>
            <td role="cell" className="result-base">
              {r.currency ? (
                <>
                  <span className="currency">{r.currency}</span>{" "}
                </>
              ) : null}
              {formatDecimal(r.range.base)}
            </td>
            <td role="cell" className="result-high">
              {formatDecimal(r.range.high)}
            </td>
            <td role="cell" className="result-grade">
              <span className={`grade grade-${(r.grade || "e").toLowerCase()}`}>{r.grade}</span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function SourcesList({ sources }: { sources: SourceRow[] }) {
  return (
    <>
      <h3>Top sources</h3>
      {sources.length === 0 ? (
        <p className="muted">No sources returned.</p>
      ) : (
        <ul role="list" className="sources">
          {sources.map((s) => (
            <li key={s.fact_id} className="source">
              <TierBadge tier={s.tier} />
              <div className="source-body">
                <p className="source-label">{s.label}</p>
                <p className="source-meta">
                  {formatSourceValue(s.value, s.currency, s.unit)}
                  {s.period ? ` · ${s.period}` : ""}
                  {s.geography ? ` · ${s.geography}` : ""}
                </p>
                <p className="source-name">
                  <ExternalLink href={s.source_url} label={`${s.source_name}: open source for ${s.label}`}>
                    {s.source_name}
                  </ExternalLink>
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function EmptyState({ address }: { address: string | null }) {
  return (
    <div className="empty">
      <p className="empty-title">{address ? "This cell has no TamSquare estimate." : "Select a cell."}</p>
      <p className="muted">Select a TAM.ESTIMATE, TAM.RANGE or TAM.SOURCE cell to see its sources.</p>
      <ul role="list" className="formulas" aria-label="TamSquare formulas">
        <li>
          <code>=TAM.ESTIMATE(question)</code>
          <span>Base TAM for a market question</span>
        </li>
        <li>
          <code>=TAM.RANGE(id, [measure])</code>
          <span>Low, base and high for TAM, SAM or SOM</span>
        </li>
        <li>
          <code>=TAM.SOURCE(id)</code>
          <span>The top sources behind an estimate</span>
        </li>
      </ul>
    </div>
  );
}

/** Sources behind the selected cell (docs/build_plan.md Phase 4, task 3). */
export function SourcesPane({ estimateId, address, onConfirmCodes }: Props) {
  const [state, setState] = useState<LoadState>({ kind: "idle" });
  const [reloadToken, setReloadToken] = useState(0);
  const [pollToken, setPollToken] = useState(0);
  const [announcement, setAnnouncement] = useState("");

  useEffect(() => {
    setAnnouncement("");
    if (!estimateId) {
      setState({ kind: "idle" });
      return;
    }
    let cancelled = false;
    setState((prev) => ({
      kind: "loading",
      forId: estimateId,
      previous: prev.kind === "loaded" && prev.forId === estimateId ? prev.data : undefined,
    }));
    fetchEstimate(estimateId).then(
      (data) => !cancelled && setState({ kind: "loaded", forId: estimateId, data }),
      (error) =>
        !cancelled && setState({ kind: "error", message: describeError(error, "Could not load this estimate.") }),
    );
    return () => {
      cancelled = true;
    };
  }, [estimateId, reloadToken]);

  // While the estimate is still working, check again every POLL_INTERVAL_MS without showing a
  // loading state. A failed check keeps what is on screen and tries again.
  const pollId = state.kind === "loaded" && isInProgress(state.data.summary.status) ? state.forId : null;
  useEffect(() => {
    if (!pollId) return;
    let cancelled = false;
    const timer = setTimeout(() => {
      fetchEstimate(pollId).then(
        (data) => {
          if (cancelled) return;
          setState({ kind: "loaded", forId: pollId, data });
          if (!isInProgress(data.summary.status)) setAnnouncement(`Estimate ${statusText(data.summary.status)}.`);
          else setPollToken((n) => n + 1);
        },
        () => !cancelled && setPollToken((n) => n + 1),
      );
    }, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [pollId, pollToken]);

  const loading = state.kind === "loading";
  const shown = state.kind === "loaded" ? state.data : state.kind === "loading" ? state.previous : undefined;

  return (
    <section aria-labelledby="sources-heading" className="section">
      <h2 id="sources-heading" tabIndex={-1}>
        Sources for the selected cell
      </h2>

      {address && (
        <p className="selection">
          <span className="selection-label">Selected</span>
          <span className="cell-chip">{address}</span>
          {shown && <StatusBadge status={shown.summary.status} />}
        </p>
      )}

      {!estimateId && <EmptyState address={address} />}

      <div aria-live="polite" aria-busy={loading} className="live">
        {loading && <p className="visually-hidden">Loading estimate…</p>}
        {loading && !shown && <Skeleton />}
        {state.kind === "error" && (
          <p role="alert" className="callout callout-danger">
            {state.message}
          </p>
        )}
        {announcement && <p className="visually-hidden">{announcement}</p>}
      </div>

      {shown && (
        <div className={loading ? "estimate is-stale" : "estimate"}>
          <StateCallout summary={shown.summary} onConfirmCodes={onConfirmCodes} />
          {shown.summary.results?.length > 0 && <ResultsTable results={shown.summary.results} />}
        </div>
      )}

      {estimateId && (
        <div className="actions">
          {(!loading || shown) && (
            <ExternalLink href={webAppEstimateUrl(estimateId)}>Open in the TamSquare web app</ExternalLink>
          )}
          <button type="button" className="ghost" onClick={() => setReloadToken((n) => n + 1)}>
            Reload
          </button>
        </div>
      )}

      {shown && shown.summary.status === "completed" && (
        <div className={loading ? "is-stale" : undefined}>
          <SourcesList sources={shown.sources} />
        </div>
      )}
    </section>
  );
}
