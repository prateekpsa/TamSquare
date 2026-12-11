"""gather_evidence(): queries → search → safe fetch → extract → validate → ledger facts.

Contract 2 (Phase 2): returns tier C/D `quoted_text` facts whose value appears in the quote and
whose quote appears in the fetched page; each cites a snapshot of the page. Confidential
estimates search SearXNG only (the gateway keeps their LLM calls local). A bad page is logged
and skipped; the function does not raise for one page.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from django.utils import timezone

from apps.agent.llm import schemas
from apps.agent.llm.gateway import LLMError, get_gateway
from apps.evidence import cache as page_cache
from apps.evidence import extract, geography, published, search, validate
from apps.evidence.fetcher import FetchedPage, FetchError, SafeFetcher
from apps.ledger.models import Fact
from apps.ledger.services import NewFact, create_fact
from apps.sources.models import DataSource
from apps.sources.snapshots import save_snapshot
from core.logging import get_logger
from core.redaction import redact_url

log = get_logger(__name__)

QUERIES_PROMPT_ID = "evidence_queries.v1"
WEB_SOURCE = "web_search"
REPORT_SOURCE = "published_research"
MAX_QUERIES = 4
RESULTS_PER_QUERY = 8


@dataclass(frozen=True)
class EvidenceRequest:
    topic: str  # e.g. "annual subscription price of veterinary practice software"
    figure_types: tuple[str, ...]  # schemas.FigureType values wanted
    geography: str | None = None
    year: int | None = None


def _queries(request: EvidenceRequest, confidentiality: str) -> list[str]:
    try:
        reply = get_gateway().structured(
            QUERIES_PROMPT_ID,
            {
                "untrusted_topic": request.topic,
                "figure_types": list(request.figure_types) or ["other"],
                "geography": request.geography or "any",
                "year": request.year or "any",
                "max_queries": MAX_QUERIES,
            },
            schemas.EvidenceQueries,
            confidentiality=confidentiality,
        )
        queries = [q.strip() for q in reply.queries if q.strip()][:MAX_QUERIES]
    except LLMError as exc:
        log.warning("evidence_queries_failed", error=str(exc)[:200])
        queries = []
    if not queries:
        parts = [request.topic, request.geography or "", str(request.year or "")]
        queries = [" ".join(p for p in parts if p)]
    return queries


def _product(estimate: Any) -> str | None:
    spec = getattr(estimate, "spec", None)
    if isinstance(spec, dict):
        product = spec.get("product")
        if isinstance(product, str):
            return product
    return None


_GROWTH_WORDS = re.compile(r"\b(cagr|growth|compound)\b", re.IGNORECASE)


def _label(fig: schemas.ExtractedFigure) -> str:
    """The fact label. A growth rate always says so, so it is never read as another figure."""
    if fig.figure_type == "growth_rate" and not _GROWTH_WORDS.search(fig.scope):
        return f"Growth rate (CAGR): {fig.scope}"[:300]
    return fig.scope


def _geography(figure: schemas.ExtractedFigure, request: EvidenceRequest) -> str:
    for candidate in (figure.geography, request.geography):
        if candidate:
            code = candidate.strip().upper()
            if schemas.GEO_PATTERN.match(code) and len(code) <= 10:
                return code
    return "WLD"


def _page_geographies(
    accepted: list[validate.ValidatedFigure],
) -> dict[int, geography.FigureGeography]:
    """The geography the page gives each market-size / growth-rate figure (by id of the item).
    Never the geography searched for: a page that does not say is UNSPEC. A growth rate with no
    geography of its own takes the one geography all the page's market sizes share."""
    out: dict[int, geography.FigureGeography] = {}
    for item in accepted:
        if item.figure.figure_type in geography.STRICT_TYPES:
            out[id(item)] = geography.resolve(item.figure)
    sizes = {
        g.code
        for item in accepted
        if item.figure.figure_type == "market_size" and (g := out.get(id(item))) is not None
    }
    for item in accepted:
        if item.figure.figure_type == "growth_rate" and id(item) in out:
            out[id(item)] = geography.inherit(out[id(item)], sizes)
    return out


class _Context:
    def __init__(self, estimate: Any, fetcher: SafeFetcher) -> None:
        self.estimate = estimate
        self.fetcher = fetcher
        self.confidentiality: str = estimate.confidentiality
        self.product = _product(estimate)
        self.sources = {
            s.slug: s for s in DataSource.objects.filter(slug__in=[WEB_SOURCE, REPORT_SOURCE])
        }

    def target_year(self, request: EvidenceRequest) -> int:
        return int(
            request.year or getattr(self.estimate, "target_year", None) or timezone.now().year
        )


def _record_page(
    ctx: _Context, request: EvidenceRequest, page: FetchedPage, text: extract.PageText
) -> list[Fact]:
    extraction = extract.extract_figures(
        text,
        url=page.url,
        topic=request.topic,
        figure_types=request.figure_types,
        geography=request.geography,
        year=request.year,
        confidentiality=ctx.confidentiality,
    )
    wanted = set(request.figure_types)
    accepted: list[validate.ValidatedFigure] = []
    for figure in extraction.figures:
        if wanted and figure.figure_type not in wanted:
            continue
        try:
            accepted.append(validate.validate_figure(figure, text.text))
        except validate.FigureRejected as exc:
            log.info("evidence_figure_rejected", url=redact_url(page.url), reason=str(exc))
    if not accepted:
        return []

    is_report = extraction.is_published_report
    source = ctx.sources[REPORT_SOURCE if is_report else WEB_SOURCE]
    host = urlsplit(page.url).hostname or "unknown"
    snapshot, _ = save_snapshot(
        source=source,
        dataset_external_id=f"web/{host}",
        dataset_title=f"Web pages from {host}",
        frequency="irregular",
        url_redacted=page.url,
        params={},
        http_status=page.status_code,
        content_type=page.content_type,
        content=page.content,
    )
    report_info = None
    if is_report:
        report_info = published.record_report(
            url=page.url,
            extraction=extraction,
            page_text=text.text,
            page_title=text.title,
            publication_date=text.publication_date,
            sitename=text.sitename,
            product=ctx.product,
        )
    publication_date = (
        report_info.report.publication_date if report_info else None
    ) or text.publication_date
    series_id = "url:" + hashlib.sha256(page.url.encode()).hexdigest()[:32]
    page_geographies = _page_geographies(accepted)
    facts: list[Fact] = []
    for item in accepted:
        fig = item.figure
        tier = published.tier_for(
            is_report=is_report,
            disclosed=bool(report_info and report_info.disclosed),
            figure_type=fig.figure_type,
            target_year=ctx.target_year(request),
            period_end=item.period_end,
            publication_date=publication_date,
        )
        fact, _created = create_fact(
            NewFact(
                label=_label(fig),
                value=item.value,
                unit=fig.unit,
                currency=item.currency,
                period_label=item.period_label,
                period_start=item.period_start,
                period_end=item.period_end,
                geography=(
                    page_geographies[id(item)].code
                    if id(item) in page_geographies
                    else _geography(fig, request)
                ),
                source=source,
                dataset=snapshot.dataset,
                series_id=series_id,
                snapshot=snapshot,
                report=report_info.report if report_info else None,
                extraction_method="quoted_text",
                extraction_path=(
                    geography.meta_for(fig, page_geographies[id(item)]).encode()
                    if id(item) in page_geographies
                    else None
                ),
                quote=fig.quote,
                page_ref=fig.page_ref,
                source_url=page.url,
                tier=tier,
                release_date=publication_date,
                retrieved_at=timezone.now(),
                extra_key={"value_text": fig.value_text, "figure_type": fig.figure_type},
            )
        )
        facts.append(fact)
    return facts


def gather_evidence(
    *,
    estimate: Any,
    requests: list[EvidenceRequest],
    max_pages: int = 6,
    fetcher: SafeFetcher | None = None,
) -> list[Fact]:
    """Search, fetch at most `max_pages` pages in total (shared round-robin across requests),
    and return the validated facts found."""
    ctx = _Context(estimate, fetcher or SafeFetcher())
    missing = {WEB_SOURCE, REPORT_SOURCE} - set(ctx.sources)
    if missing:
        log.error("evidence_sources_missing", missing=sorted(missing))
        return []

    candidates: list[list[search.SearchResult]] = []
    for request in requests:
        queries = _queries(request, ctx.confidentiality)
        candidates.append(
            search.search(
                queries, confidentiality=ctx.confidentiality, max_results=RESULTS_PER_QUERY
            )
        )

    facts: list[Fact] = []
    seen_urls: set[str] = set()
    fetched = 0
    cursors = [0] * len(requests)
    while fetched < max_pages:
        progressed = False
        for i, request in enumerate(requests):
            if fetched >= max_pages:
                break
            results = candidates[i]
            while cursors[i] < len(results) and results[cursors[i]].url in seen_urls:
                cursors[i] += 1
            if cursors[i] >= len(results):
                continue
            result = results[cursors[i]]
            cursors[i] += 1
            seen_urls.add(result.url)
            fetched += 1
            progressed = True
            facts.extend(_process(ctx, request, result.url))
        if not progressed:
            break
    unique = list({f.pk: f for f in facts}.values())
    log.info("evidence_gathered", pages=fetched, facts=len(unique))
    return unique


def _fetch(ctx: _Context, url: str) -> FetchedPage:
    """The page, from the cache when this URL was fetched recently (never for confidential)."""
    cached = page_cache.get_page(url, ctx.confidentiality)
    if cached is not None:
        log.info("web_fetch", url=redact_url(url), status=200, cache_hit=True)
        return cached
    page = ctx.fetcher.fetch(url)
    page_cache.put_page(url, page, ctx.confidentiality)
    return page


def _process(ctx: _Context, request: EvidenceRequest, url: str) -> list[Fact]:
    safe_url = redact_url(url)
    try:
        page = _fetch(ctx, url)
        text = extract.page_text(page)
        return _record_page(ctx, request, page, text)
    except (FetchError, extract.UnsupportedContent) as exc:
        log.info("evidence_page_skipped", url=safe_url, reason=str(exc)[:200])
    except LLMError as exc:
        log.warning("evidence_extraction_failed", url=safe_url, error=str(exc)[:200])
    except Exception as exc:  # one bad page must not stop the run
        log.warning("evidence_page_failed", url=safe_url, error=type(exc).__name__)
    return []
