"""What geography a web figure covers, and whether it is the target market's (extract_figures.v3).

A market report states its size for a country, a region or the whole world. Treating a figure
as the target geography's because that is the geography we searched for hides the difference:
a global figure scaled by a guessed percentage looks like a national one. Rules:

- The geography of a market-size figure (and the growth rate that goes with it) comes only from
  what the page says (`geography_scope`, `geography`), never from the geography of the request.
  A page that does not say gets UNSPEC, a region REGION (or its own code, if it has one), and
  the whole world WLD. Only an exact match with the target geography is the target market.
- A quote that itself says "global" or "worldwide" overrides a country the model reported
  (defence in depth: the safe direction is to skip a figure, never to accept it).
- The scope, the metric and the geographic words are kept with the fact, as JSON in
  `Fact.extraction_path` (the ledger has no other free-form field on a fact), so the published
  method and reviewers can see what the figure really measures: see `FigureMeta`.
- Using a figure of a wider geography needs an explicit, evidence-based share (for example
  official GDP, population or consumption facts) recorded as its own traced step. Until a
  calculation node for that exists, such a figure is not used for the target market; the
  reason is recorded (`mismatch_reason`) and shown to the user.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from typing import Any

from apps.agent.llm import schemas

WORLD = "WLD"
UNSPECIFIED = "UNSPEC"  # the page does not say which geography a figure covers
REGION = "REGION"  # a group of countries or a continent that has no code of its own

# Codes sources use that differ from ISO 3166-1 alpha-2 (the codes of the ledger and of the
# market spec).
_ALIASES = {"UK": "GB", "EL": "GR", "WORLD": WORLD, "GLOBAL": WORLD, "WW": WORLD}
_GLOBAL_WORDS = re.compile(
    r"\b(global(ly)?|worldwide|world[- ]wide|across the (globe|world))\b", re.IGNORECASE
)

# Figure types whose geography must come from the page (a price or an adoption rate on a page
# for one country is used as that country's; a market size is the one that gets mixed up).
STRICT_TYPES = frozenset({"market_size", "growth_rate"})


def normalise_code(code: str | None) -> str | None:
    """ISO 3166-1 alpha-2 (or 3166-2 or WLD) in upper case, with common aliases mapped; None if
    it is not a code."""
    if not code:
        return None
    value = _ALIASES.get(code.strip().upper(), code.strip().upper())
    return value if schemas.GEO_PATTERN.match(value) and len(value) <= 10 else None


def quote_says_global(text: str | None) -> bool:
    return bool(text and _GLOBAL_WORDS.search(text))


@dataclass(frozen=True)
class FigureGeography:
    scope: str  # country | region | worldwide | unspecified
    code: str  # what is stored in Fact.geography
    name: str | None = None


def resolve(figure: schemas.ExtractedFigure) -> FigureGeography:
    """The geography the page gives the figure; the request's geography plays no part."""
    code = normalise_code(figure.geography)
    scope = figure.geography_scope
    if scope is None:  # extract_figures.v2 (or an older reply): only the code can tell
        scope = "worldwide" if code == WORLD else "country" if code else "unspecified"
    if scope == "country" and (code is None or code == WORLD):
        scope = "unspecified"  # a country without a code is not a usable match
    if scope == "country" and quote_says_global(figure.quote):
        scope = "worldwide"
    if scope == "worldwide":
        return FigureGeography(scope, WORLD, figure.geography_name)
    if scope == "country" and code is not None:
        return FigureGeography(scope, code, figure.geography_name)
    if scope == "region":
        return FigureGeography(scope, code or REGION, figure.geography_name)
    return FigureGeography("unspecified", UNSPECIFIED, figure.geography_name)


def inherit(growth: FigureGeography, market: set[str]) -> FigureGeography:
    """A growth rate with no geography of its own takes the one geography of the page's
    market-size figures, if they all agree."""
    if growth.scope == "unspecified" and len(market) == 1:
        (code,) = market
        scope = "worldwide" if code == WORLD else "country"
        return FigureGeography(scope, code, growth.name)
    return growth


def matches_target(fact_geography: str | None, target: str | None) -> bool:
    return bool(fact_geography and target) and normalise_code(fact_geography) == normalise_code(
        target
    )


def mismatch_reason(fact_geography: str | None, target: str) -> str:
    """Why a market-size figure is not the target geography's; empty when it is."""
    if matches_target(fact_geography, target):
        return ""
    where = {
        WORLD: "worldwide",
        UNSPECIFIED: "no geography stated on the page",
        REGION: "a region",
    }.get(fact_geography or "", f"{fact_geography}")
    return (
        f"the figure covers {where}, not {target}; using it would need an explicit, "
        "evidence-based share of the target geography, which is not derived, so it is not used"
    )


@dataclass(frozen=True)
class FigureMeta:
    """What a figure measures, as stated on its page; stored as JSON in Fact.extraction_path."""

    geography_scope: str | None = None
    geography_name: str | None = None
    metric: str | None = None
    currency: str | None = None  # the currency the page states, before any conversion

    def encode(self) -> str | None:
        data = {k: v for k, v in asdict(self).items() if v}
        return json.dumps(data, sort_keys=True, ensure_ascii=False)[:500] if data else None


def decode_meta(path: str | None) -> FigureMeta | None:
    if not path or not path.startswith("{"):
        return None
    try:
        raw: Any = json.loads(path)
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    return FigureMeta(
        **{k: str(v) for k, v in raw.items() if k in FigureMeta.__dataclass_fields__ and v}
    )


_NOT_A_METRIC = re.compile(
    r"\b(is|are|was|were|valued|projected|expected|estimated|reach|grow|market (size|value))\b",
    re.IGNORECASE,
)


def _metric(text: str | None) -> str | None:
    """The metric as the page words it; the wording around a number is not a metric."""
    value = (text or "").strip()[:100]
    return None if not value or _NOT_A_METRIC.search(value) else value


def meta_for(figure: schemas.ExtractedFigure, geography: FigureGeography) -> FigureMeta:
    return FigureMeta(
        geography_scope=geography.scope,
        geography_name=(geography.name or "").strip()[:100] or None,
        metric=_metric(figure.metric),
        currency=figure.currency,
    )


def effective_geography(fact: Any) -> str:
    """The geography to match a stored market-size fact on. A fact recorded before the page's
    own geography was kept (no figure metadata) whose quote says "global" or "worldwide" is
    worldwide, whatever geography was stored for it (it used to be the one searched for)."""
    stored = str(getattr(fact, "geography", "") or "")
    if decode_meta(getattr(fact, "extraction_path", None)) is None and quote_says_global(
        getattr(fact, "quote", None)
    ):
        return WORLD
    return stored


def fact_mismatch(fact: Any, target: str) -> str:
    """Why a stored web market-size fact is not the target geography's ('' if it is)."""
    return mismatch_reason(effective_geography(fact), target)
