"""Published research (large-firm and other market reports) and the tier rules for web facts.

- A report page becomes a `PublishedReport` (one row per URL). `method_disclosed` is true only
  if the extraction says so AND the page text itself contains methodology language
  (conservative check); it drives tier C (disclosed) or D (not disclosed).
- Age rule: a figure whose publication year or period is more than 3 years before the
  estimate's target year is tier D.
- Other web pages: a price quoted on a page (vendor pricing) is tier C; anything else
  (press, blogs, analyst summaries without a traceable method) is tier D.
- Scope match (exact / partial / none) between a figure's scope and the MarketSpec product is
  relative to an estimate, so it is computed when an estimate is shown (`scope_match_for_fact`)
  rather than stored on the shared fact. The match against the estimate that found the report
  is also noted in `method_notes` for reviewers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

from apps.agent.llm.schemas import ExtractionResult
from apps.evidence import geography
from apps.ledger.models import Fact, PublishedReport

MAX_AGE_YEARS = 3
ScopeMatch = Literal["exact", "partial", "none"]

_METHOD_RE = re.compile(
    r"\b(methodolog(y|ies)|research methods?|our approach|approach and method"
    r"|we surveyed|survey(ed)? of \d|sample (size|of)|\d[\d,]* respondents|respondents"
    r"|data (was|were) (collected|gathered)|primary research|secondary research"
    r"|bottom-up|top-down|interviews? with|data sources)\b",
    re.IGNORECASE,
)


def method_evidence(text: str) -> list[str]:
    """Methodology phrases found in the page text (lower-case, unique, in order)."""
    return list(dict.fromkeys(m.group(0).lower() for m in _METHOD_RE.finditer(text)))


def method_disclosed(extraction: ExtractionResult, page_text: str) -> bool:
    return bool(extraction.method_disclosed and method_evidence(page_text))


def is_stale(target_year: int | None, *years: int | None) -> bool:
    """True if any known year is more than MAX_AGE_YEARS before the target year."""
    if target_year is None:
        return False
    return any(y is not None and target_year - y > MAX_AGE_YEARS for y in years)


def tier_for(
    *,
    is_report: bool,
    disclosed: bool,
    figure_type: str,
    target_year: int | None,
    period_end: date,
    publication_date: date | None,
) -> str:
    """Web evidence is tier C or D only, never A or B."""
    if is_stale(target_year, period_end.year, publication_date.year if publication_date else None):
        return "D"
    if is_report:
        return "C" if disclosed else "D"
    return "C" if figure_type == "price" else "D"


# --- Scope matching --------------------------------------------------------------------------

_STOP = frozenset(
    {
        "the", "a", "an", "of", "for", "in", "and", "or", "to", "by", "on", "with", "at", "per",
        "market", "size", "global", "worldwide", "total", "value", "revenue", "revenues",
        "industry", "sales", "spending", "spend", "annual", "estimated", "estimate", "segment",
    }
)  # fmt: skip
_GEO_WORDS = frozenset(
    {
        "united", "state", "states", "kingdom", "america", "american", "north", "south", "latin",
        "europe", "european", "asia", "asian", "pacific", "africa", "india", "indian", "china",
        "japan", "germany", "france", "brazil", "canada", "australia", "middle", "east", "world",
    }
)  # fmt: skip
_WORD = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    out: set[str] = set()
    for word in _WORD.findall(text.lower()):
        if word in _STOP or word.isdigit():
            continue
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        out.add(word)
    return out


def scope_match(scope: str, product: str) -> ScopeMatch:
    """exact: same subject words; partial: some shared words; none: nothing in common."""
    a, b = _tokens(scope), _tokens(product)
    if not a or not b:
        return "none"
    if b <= a and all(len(t) <= 3 or t in _GEO_WORDS for t in a - b):
        return "exact"  # same subject; the scope may add a geography
    return "partial" if a & b else "none"


def scope_match_for_fact(fact: Fact, product: str) -> ScopeMatch:
    return scope_match(fact.label, product)


# --- Report rows -----------------------------------------------------------------------------


@dataclass(frozen=True)
class ReportInfo:
    report: PublishedReport
    disclosed: bool


def record_report(
    *,
    url: str,
    extraction: ExtractionResult,
    page_text: str,
    page_title: str | None,
    publication_date: date | None,
    sitename: str | None,
    product: str | None,
) -> ReportInfo:
    """Create (or reuse, by URL) the PublishedReport for a report page."""
    existing = PublishedReport.objects.filter(url=url).first()
    if existing is not None:
        return ReportInfo(existing, existing.method_disclosed)
    disclosed = method_disclosed(extraction, page_text)
    evidence = method_evidence(page_text)
    notes = []
    if extraction.method_disclosed and not disclosed:
        notes.append("Extraction reported a method, but no methodology text was found on the page.")
    if evidence:
        notes.append("Methodology terms on the page: " + ", ".join(evidence[:8]) + ".")
    if product:
        scopes = sorted({f.scope for f in extraction.figures})[:3]
        matches = [f"{s!r} → {scope_match(s, product)}" for s in scopes]
        if matches:
            notes.append(f"Scope match against {product!r}: " + "; ".join(matches) + ".")
    stated = sorted(
        {
            f"{g.name or g.code} ({g.scope})"
            for f in extraction.figures
            if f.figure_type == "market_size" and (g := geography.resolve(f))
        }
    )
    if stated:
        notes.append(
            "Geography of the market sizes, as stated on the page: " + ", ".join(stated[:4]) + "."
        )
    report = PublishedReport.objects.create(
        publisher=(extraction.publisher or sitename or _host(url))[:200],
        title=(extraction.report_title or page_title or url)[:500],
        publication_date=publication_date,
        url=url,
        method_disclosed=disclosed,
        method_notes=" ".join(notes),
    )
    return ReportInfo(report, disclosed)


def _host(url: str) -> str:
    from urllib.parse import urlsplit

    return urlsplit(url).hostname or "unknown"
