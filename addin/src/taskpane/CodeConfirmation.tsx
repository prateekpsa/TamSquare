import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError } from "../api/errors";
import { confirmCodeMappings, getCodeMappings, searchCodes } from "../api/estimates";
import type { ConfirmMapping, TaxonomyCode } from "../api/types";
import { webAppEstimateUrl } from "../config";
import { clearAwaiting } from "../shared/estimateRegistry";
import { ExternalLink } from "./ExternalLink";

const SYSTEMS = ["naics_2022", "nace_r2_1", "nic_2008", "isic_r4", "hs_2022", "uk_sic_2007"];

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

function describeError(error: unknown): string {
  return error instanceof ApiError ? `${error.message} (${error.code})` : "Something went wrong.";
}

const mappingKey = (m: { geography: string; system: string; code: string }) => `${m.geography}|${m.system}|${m.code}`;

/** Code confirmation for an estimate in `awaiting_confirmation` (api_contracts.md §4.6). */
export function CodeConfirmation({ estimateId, question, onBack }: Props) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const [mappings, setMappings] = useState<EditableMapping[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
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
      .catch((err) => !cancelled && setError(describeError(err)))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [estimateId]);

  function toggleNiche(key: string) {
    setMappings((list) => list.map((m) => (m.key === key ? { ...m, is_niche: !m.is_niche } : m)));
  }

  function remove(key: string) {
    setMappings((list) => list.filter((m) => m.key !== key));
    setStatus("Mapping removed.");
  }

  function add(hit: TaxonomyCode) {
    const geo = geography.trim().toUpperCase();
    if (!/^[A-Z]{2,3}$/.test(geo)) {
      setError("Enter the geography (ISO country code) the code applies to.");
      return;
    }
    const entry: EditableMapping = {
      key: mappingKey({ geography: geo, system: hit.system, code: hit.code }),
      geography: geo,
      system: hit.system,
      code: hit.code,
      title: hit.title,
      is_niche: false,
    };
    setError(null);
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
      setError(describeError(err));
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
      setDone(true);
      setStatus("Codes confirmed. The estimate is running; the cell updates when it completes.");
    } catch (err) {
      setError(describeError(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section aria-labelledby="confirm-heading" className="card">
      <h2 id="confirm-heading" ref={headingRef} tabIndex={-1}>
        Confirm industry codes
      </h2>
      {question && <p className="muted">{question}</p>}
      <p className="row">
        <button type="button" className="link-button" onClick={onBack}>
          Back
        </button>
        <ExternalLink href={webAppEstimateUrl(estimateId)}>Open in the web app</ExternalLink>
      </p>

      <div aria-live="polite" className="visually-hidden">
        {status}
      </div>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}

      {loading ? (
        <p aria-live="polite">Loading proposed codes…</p>
      ) : done ? (
        <p className="success">{status}</p>
      ) : (
        <>
          <h3>Proposed mappings</h3>
          {mappings.length === 0 ? (
            <p className="muted">No mappings. Search for codes below to add some.</p>
          ) : (
            <ul className="mappings">
              {mappings.map((m) => (
                <li key={m.key}>
                  <div>
                    <strong>
                      {m.geography} · {m.system} {m.code}
                    </strong>
                    {m.title ? ` — ${m.title}` : ""}
                    {m.confidence ? <span className="muted"> (confidence {m.confidence})</span> : null}
                  </div>
                  <div className="row">
                    <label className="checkbox">
                      <input type="checkbox" checked={m.is_niche} onChange={() => toggleNiche(m.key)} />
                      Niche code
                    </label>
                    <button
                      type="button"
                      className="link-button"
                      onClick={() => remove(m.key)}
                      aria-label={`Remove ${m.geography} ${m.system} ${m.code}`}
                    >
                      Remove
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}

          <h3>Add a code</h3>
          <form onSubmit={onSearch} className="search">
            <div className="field">
              <label htmlFor="code-search">Search codes</label>
              <input id="code-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)} />
            </div>
            <div className="field-row">
              <div className="field">
                <label htmlFor="code-system">System</label>
                <select id="code-system" value={system} onChange={(e) => setSystem(e.target.value)}>
                  {SYSTEMS.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="code-geo">Geography</label>
                <input
                  id="code-geo"
                  value={geography}
                  maxLength={3}
                  onChange={(e) => setGeography(e.target.value)}
                  placeholder="US"
                />
              </div>
            </div>
            <button type="submit" disabled={searching} aria-busy={searching}>
              {searching ? "Searching…" : "Search"}
            </button>
          </form>

          {hits && (
            <ul className="hits" aria-label="Search results">
              {hits.length === 0 && <li className="muted">No codes found.</li>}
              {hits.map((h) => (
                <li key={`${h.system}|${h.code}`} className="row">
                  <span>
                    {h.system} {h.code} — {h.title}
                  </span>
                  <button type="button" onClick={() => add(h)} aria-label={`Add ${h.system} ${h.code} ${h.title}`}>
                    Add
                  </button>
                </li>
              ))}
            </ul>
          )}

          <button
            type="button"
            className="primary"
            onClick={onConfirm}
            disabled={submitting || mappings.length === 0}
            aria-busy={submitting}
          >
            {submitting ? "Confirming…" : `Confirm ${mappings.length} mapping${mappings.length === 1 ? "" : "s"}`}
          </button>
        </>
      )}
    </section>
  );
}
