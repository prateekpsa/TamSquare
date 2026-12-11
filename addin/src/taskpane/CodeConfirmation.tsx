import { useEffect, useRef, useState, type FormEvent } from "react";
import { confirmCodeMappings, getCodeMappings, searchCodes } from "../api/estimates";
import type { ConfirmMapping, TaxonomyCode } from "../api/types";
import { webAppEstimateUrl } from "../config";
import { clearAwaiting } from "../shared/estimateRegistry";
import { describeError } from "./errors";
import { ExternalLink } from "./ExternalLink";
import { SYSTEMS, formatConfidence, systemLabel } from "./format";
import { BackIcon } from "./icons";

interface EditableMapping extends ConfirmMapping {
  key: string;
  title?: string;
  confidence?: string;
}

interface Props {
  estimateId: string;
  question?: string;
  onBack: () => void;
}

/** Where an API error came from, so the alert sits next to the control the user just used. */
type ErrorPlace = "load" | "search" | "confirm";

const GENERIC_ERROR = "Something went wrong.";
const GEOGRAPHY_ERROR = "Enter the geography (ISO country code) the code applies to.";

const mappingKey = (m: { geography: string; system: string; code: string }) => `${m.geography}|${m.system}|${m.code}`;

/** Code confirmation for an estimate in `awaiting_confirmation` (api_contracts.md §4.6). */
export function CodeConfirmation({ estimateId, question, onBack }: Props) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const proposedRef = useRef<HTMLHeadingElement>(null);
  const successRef = useRef<HTMLHeadingElement>(null);
  const [mappings, setMappings] = useState<EditableMapping[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ place: ErrorPlace; message: string } | null>(null);
  const [geoError, setGeoError] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [done, setDone] = useState(false);

  const [query, setQuery] = useState("");
  const [system, setSystem] = useState(SYSTEMS[0]);
  const [geography, setGeography] = useState("");
  const [searching, setSearching] = useState(false);
  const [hits, setHits] = useState<TaxonomyCode[] | null>(null);

  useEffect(() => {
    headingRef.current?.focus();
  }, []);

  useEffect(() => {
    if (done) successRef.current?.focus();
  }, [done]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    getCodeMappings(estimateId)
      .then(({ results }) => {
        if (cancelled) return;
        const list = (results ?? []).map((m) => ({
          key: mappingKey(m),
          geography: m.geography,
          system: m.system,
          code: m.code,
          title: m.title,
          confidence: m.confidence,
          is_niche: m.is_niche,
        }));
        setMappings(list);
        if (list[0]) {
          setGeography(list[0].geography);
          setSystem(list[0].system);
        }
      })
      .catch((err) => !cancelled && setError({ place: "load", message: describeError(err, GENERIC_ERROR) }))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [estimateId]);

  const geo = geography.trim().toUpperCase();
  const isAdded = (hit: TaxonomyCode) =>
    mappings.some((m) => m.geography === geo && m.system === hit.system && m.code === hit.code);

  function toggleNiche(key: string) {
    setMappings((list) => list.map((m) => (m.key === key ? { ...m, is_niche: !m.is_niche } : m)));
  }

  function remove(key: string) {
    setMappings((list) => list.filter((m) => m.key !== key));
    setStatus("Mapping removed.");
    // The button that had focus is gone; continue from the list heading.
    proposedRef.current?.focus();
  }

  function add(hit: TaxonomyCode) {
    if (!/^[A-Z]{2,3}$/.test(geo)) {
      setGeoError(GEOGRAPHY_ERROR);
      return;
    }
    if (isAdded(hit)) return;
    const entry: EditableMapping = {
      key: mappingKey({ geography: geo, system: hit.system, code: hit.code }),
      geography: geo,
      system: hit.system,
      code: hit.code,
      title: hit.title,
      is_niche: false,
    };
    setGeoError(null);
    setMappings((list) => (list.some((m) => m.key === entry.key) ? list : [...list, entry]));
    setStatus(`Added ${hit.code} ${hit.title} for ${geo}.`);
  }

  async function onSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setError(null);
    try {
      const { results } = await searchCodes(query.trim(), system);
      setHits(results ?? []);
      setStatus(`${results?.length ?? 0} codes found.`);
    } catch (err) {
      setError({ place: "search", message: describeError(err, GENERIC_ERROR) });
    } finally {
      setSearching(false);
    }
  }

  async function onConfirm() {
    if (submitting || mappings.length === 0) return;
    setSubmitting(true);
    setError(null);
    try {
      await confirmCodeMappings(
        estimateId,
        mappings.map(({ geography: g, system: s, code, is_niche }) => ({ geography: g, system: s, code, is_niche })),
      );
      clearAwaiting(estimateId);
      setStatus(null);
      setDone(true);
    } catch (err) {
      setError({ place: "confirm", message: describeError(err, GENERIC_ERROR) });
    } finally {
      setSubmitting(false);
    }
  }

  const alertFor = (place: ErrorPlace) =>
    error?.place === place ? (
      <p role="alert" className="callout callout-danger">
        {error.message}
      </p>
    ) : null;

  const count = mappings.length;
  const editing = !loading && !done && error?.place !== "load";

  return (
    <section aria-labelledby="confirm-heading" className="section confirm">
      <h2 id="confirm-heading" ref={headingRef} tabIndex={-1}>
        Confirm industry codes
      </h2>
      {question && <p className="question">{question}</p>}
      <p className="meta-link">
        <ExternalLink href={webAppEstimateUrl(estimateId)}>Open in the web app</ExternalLink>
      </p>

      <div aria-live="polite" className="visually-hidden">
        {status}
      </div>
      {alertFor("load")}

      {loading ? (
        <div aria-busy="true">
          <p className="visually-hidden">Loading proposed codes…</p>
          <div className="skeleton" aria-hidden="true">
            <span className="skeleton-bar skeleton-short" />
            <span className="skeleton-bar skeleton-long" />
            <span className="skeleton-bar skeleton-medium" />
            <span className="skeleton-bar skeleton-long" />
          </div>
        </div>
      ) : done ? (
        <div className="callout callout-success">
          <h3 ref={successRef} tabIndex={-1} className="callout-title">
            Codes confirmed
          </h3>
          <p>The estimate is running. The cell updates when it completes.</p>
          <button type="button" onClick={onBack}>
            Back to sources
          </button>
        </div>
      ) : editing ? (
        <>
          <h3 ref={proposedRef} tabIndex={-1}>
            Proposed mappings
          </h3>
          {count === 0 ? (
            <p className="muted">No mappings. Search for codes below to add some.</p>
          ) : (
            <ul role="list" className="mappings">
              {mappings.map((m) => {
                const confidence = formatConfidence(m.confidence);
                return (
                  <li key={m.key} className="mapping">
                    <p className="mapping-name">
                      <span className="code">{m.code}</span>
                      {m.title ? <span className="mapping-title">{m.title}</span> : null}
                    </p>
                    <p className="mapping-meta">
                      {m.geography} · {systemLabel(m.system)}
                      {confidence ? ` · ${confidence} confidence` : null}
                    </p>
                    <div className="mapping-actions">
                      <label className="checkbox">
                        <input type="checkbox" checked={m.is_niche} onChange={() => toggleNiche(m.key)} />
                        Niche code
                      </label>
                      <button
                        type="button"
                        className="ghost"
                        onClick={() => remove(m.key)}
                        aria-label={`Remove ${m.geography} ${systemLabel(m.system)} ${m.code}`}
                      >
                        Remove
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          <h3>Add a code</h3>
          <form onSubmit={onSearch} className="search" role="search">
            <div className="field">
              <label htmlFor="code-search">Search codes</label>
              <input
                id="code-search"
                type="search"
                value={query}
                placeholder="For example, veterinary"
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <div className="field-row">
              <div className="field field-grow">
                <label htmlFor="code-system">System</label>
                <select id="code-system" value={system} onChange={(e) => setSystem(e.target.value)}>
                  {SYSTEMS.map((s) => (
                    <option key={s} value={s}>
                      {systemLabel(s)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field field-geo">
                <label htmlFor="code-geo">Geography</label>
                <input
                  id="code-geo"
                  value={geography}
                  maxLength={3}
                  autoCapitalize="characters"
                  spellCheck={false}
                  onChange={(e) => {
                    setGeography(e.target.value);
                    if (geoError) setGeoError(null);
                  }}
                  placeholder="US"
                  aria-invalid={geoError ? true : undefined}
                  aria-describedby={geoError ? "code-geo-error" : undefined}
                />
              </div>
            </div>
            {geoError && (
              <p id="code-geo-error" role="alert" className="field-error">
                {geoError}
              </p>
            )}
            <button type="submit" disabled={searching} aria-busy={searching}>
              {searching ? "Searching…" : "Search"}
            </button>
          </form>
          {alertFor("search")}

          {hits && (
            <ul role="list" className="hits" aria-label="Search results">
              {hits.length === 0 && <li className="muted">No codes found.</li>}
              {hits.map((h) => {
                const added = isAdded(h);
                const name = `${systemLabel(h.system)} ${h.code} ${h.title}`;
                return (
                  <li key={`${h.system}|${h.code}`} className="hit">
                    <p className="hit-text">
                      <span className="code">{h.code}</span> {h.title}
                    </p>
                    <button
                      type="button"
                      className="small"
                      onClick={() => add(h)}
                      aria-disabled={added || undefined}
                      aria-label={added ? `Added: ${name}` : `Add ${name}`}
                    >
                      {added ? "Added" : "Add"}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </>
      ) : null}

      {!done && (
        <div className="action-bar">
          {alertFor("confirm")}
          <div className="action-bar-buttons">
            <button type="button" onClick={onBack}>
              <BackIcon />
              Back
            </button>
            {editing && (
              <button
                type="button"
                className="primary"
                onClick={onConfirm}
                disabled={submitting || count === 0}
                aria-busy={submitting}
              >
                {submitting ? "Confirming…" : `Confirm ${count} mapping${count === 1 ? "" : "s"}`}
              </button>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
