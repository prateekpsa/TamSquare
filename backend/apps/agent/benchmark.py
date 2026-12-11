"""Accuracy benchmark: load reference cases, score estimates against them, summarise.

Pure functions only (no database, no network) so the scoring rules can be tested on their own.
The rules come from ``data/benchmarks/README.md`` (decided 11 Dec 2026):

- a case is *within x2* when the tool's base value lies in ``[published / 2, published * 2]``;
- ``log10(base / published)`` is reported for every scored case;
- the tool's own low-to-high range containing the published value is a secondary check, so a very
  wide range cannot pass on its own (it is reported next to the width of the range).

``docs/accuracy_plan.md`` workstream A describes how this is used.
"""

from __future__ import annotations

import csv
import hashlib
import math
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

BAND = Decimal(2)
HOLDOUT_BUCKETS = 5  # one case in five is held out from tuning and calibration

REQUIRED_COLUMNS = (
    "name",
    "question",
    "expected_low",
    "expected_high",
    "currency",
    "reference_url",
)
# Columns added for the accuracy benchmark (docs/accuracy_plan.md workstream A). Older files
# without them still load; the values are then empty and the case is scored without them.
OPTIONAL_COLUMNS = (
    "target_year",
    "geography",
    "buyer_type",
    "circular_with",
    "reviewed_by",
    "reviewed_on",
    "source_type",
)


class CaseFileError(ValueError):
    """The cases file is malformed."""


@dataclass(frozen=True)
class Case:
    name: str
    question: str
    low: Decimal
    high: Decimal
    currency: str
    reference_url: str
    target_year: int | None = None
    geography: str = ""
    buyer_type: str = ""
    circular_with: str = ""
    reviewed_by: str = ""
    reviewed_on: str = ""
    source_type: str = ""

    @property
    def published(self) -> Decimal:
        """The reference value: the figure itself for a point, else the geometric mean."""
        if self.low == self.high:
            return self.low
        return Decimal(str(math.sqrt(float(self.low) * float(self.high))))

    @property
    def reviewed(self) -> bool:
        return bool(self.reviewed_by.strip() and self.reviewed_on.strip())

    @property
    def circular(self) -> bool:
        return bool(self.circular_with.strip())

    @property
    def holdout(self) -> bool:
        return is_holdout(self.name)


def is_holdout(name: str) -> bool:
    """Stable split by name: about one case in five is held out from tuning."""
    digest = hashlib.sha256(name.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % HOLDOUT_BUCKETS == 0


def _decimal(raw: str, column: str, name: str) -> Decimal:
    try:
        value = Decimal(raw.strip().replace(",", ""))
    except InvalidOperation as exc:
        raise CaseFileError(f"{name}: {column} is not a number: {raw!r}") from exc
    if not value.is_finite() or value <= 0:
        raise CaseFileError(f"{name}: {column} must be a positive number, got {raw!r}")
    return value


def parse_case(row: Mapping[str, str]) -> Case:
    name = (row.get("name") or "").strip()
    if not name:
        raise CaseFileError("a row has no name")
    missing = [c for c in REQUIRED_COLUMNS if not (row.get(c) or "").strip()]
    if missing:
        raise CaseFileError(f"{name}: missing {', '.join(missing)}")
    low = _decimal(row["expected_low"], "expected_low", name)
    high = _decimal(row["expected_high"], "expected_high", name)
    if low > high:
        raise CaseFileError(f"{name}: expected_low is above expected_high")
    year_raw = (row.get("target_year") or "").strip()
    try:
        year = int(year_raw) if year_raw else None
    except ValueError as exc:
        raise CaseFileError(f"{name}: target_year is not a year: {year_raw!r}") from exc
    if year is not None and not 2000 <= year <= 2100:
        raise CaseFileError(f"{name}: target_year out of range: {year}")
    buyer = (row.get("buyer_type") or "").strip().upper()
    if buyer not in ("", "B2B", "B2C"):
        raise CaseFileError(f"{name}: buyer_type must be B2B or B2C, got {buyer!r}")
    return Case(
        name=name,
        question=row["question"].strip(),
        low=low,
        high=high,
        currency=row["currency"].strip().upper(),
        reference_url=row["reference_url"].strip(),
        target_year=year,
        geography=(row.get("geography") or "").strip().upper(),
        buyer_type=buyer,
        circular_with=(row.get("circular_with") or "").strip(),
        reviewed_by=(row.get("reviewed_by") or "").strip(),
        reviewed_on=(row.get("reviewed_on") or "").strip(),
        source_type=(row.get("source_type") or "").strip(),
    )


def load_cases(
    path: str | Path,
    *,
    include_unreviewed: bool = False,
    only: Sequence[str] | None = None,
) -> tuple[list[Case], list[str]]:
    """Read the cases file. Returns (cases to run, names skipped because unreviewed)."""
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = set(reader.fieldnames or [])
        absent = [c for c in REQUIRED_COLUMNS if c not in header]
        if absent:
            raise CaseFileError(f"{path}: missing columns {', '.join(absent)}")
        cases = [parse_case(row) for row in reader]
    names = [c.name for c in cases]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise CaseFileError(f"duplicate case names: {', '.join(duplicates)}")
    if only:
        wanted = set(only)
        unknown = wanted - set(names)
        if unknown:
            raise CaseFileError(f"unknown case names: {', '.join(sorted(unknown))}")
        cases = [c for c in cases if c.name in wanted]
    skipped: list[str] = []
    if not include_unreviewed:
        skipped = [c.name for c in cases if not c.reviewed]
        cases = [c for c in cases if c.reviewed]
    return cases, skipped


@dataclass
class CaseScore:
    name: str
    scored: bool
    reason: str = ""  # why a case was not scored
    published: Decimal | None = None
    base: Decimal | None = None
    low: Decimal | None = None
    high: Decimal | None = None
    log10_error: float | None = None
    within_x2: bool | None = None
    range_contains: bool | None = None
    range_width: float | None = None  # log10(high / low)
    grade: str = ""
    status: str = ""
    year_matched: bool | None = None
    geography: str = ""
    buyer_type: str = ""
    circular: bool = False
    holdout: bool = False
    reviewed: bool = False

    def as_dict(self) -> dict[str, Any]:
        out = asdict(self)
        for key in ("published", "base", "low", "high"):
            out[key] = None if out[key] is None else str(out[key])
        return out


def score_case(
    case: Case,
    *,
    base: Decimal | None,
    low: Decimal | None,
    high: Decimal | None,
    currency: str | None,
    grade: str = "",
    status: str = "",
    estimate_year: int | None = None,
) -> CaseScore:
    """Score one estimate against its reference. A case with no usable result is not scored."""
    score = CaseScore(
        name=case.name,
        scored=False,
        published=case.published,
        base=base,
        low=low,
        high=high,
        grade=grade,
        status=status,
        year_matched=None
        if case.target_year is None or estimate_year is None
        else (case.target_year == estimate_year),
        geography=case.geography,
        buyer_type=case.buyer_type,
        circular=case.circular,
        holdout=case.holdout,
        reviewed=case.reviewed,
    )
    if base is None:
        score.reason = "no_result"
        return score
    if currency and currency.upper() != case.currency:
        score.reason = f"currency_mismatch:{currency.upper()}"
        return score
    if base <= 0:
        score.reason = "non_positive_result"
        return score
    published = case.published
    score.scored = True
    score.log10_error = math.log10(float(base / published))
    score.within_x2 = published / BAND <= base <= published * BAND
    if low is not None and high is not None and low > 0 and high >= low:
        score.range_contains = low <= published <= high
        score.range_width = math.log10(float(high / low))
    return score


def _rate(flags: Iterable[bool | None]) -> float | None:
    values = [f for f in flags if f is not None]
    return round(sum(values) / len(values), 3) if values else None


def _median(values: Iterable[float | None]) -> float | None:
    items = [v for v in values if v is not None]
    return round(statistics.median(items), 3) if items else None


def _group(scores: Sequence[CaseScore]) -> dict[str, Any]:
    scored = [s for s in scores if s.scored]
    return {
        "cases": len(scores),
        "scored": len(scored),
        "no_result": sum(1 for s in scores if s.reason == "no_result"),
        "within_x2_of_scored": _rate(s.within_x2 for s in scored),
        # a case with no result counts as a miss here, so refusing is not free
        "within_x2_of_all": (
            round(sum(1 for s in scored if s.within_x2) / len(scores), 3) if scores else None
        ),
        "median_abs_log10_error": _median(
            abs(s.log10_error) if s.log10_error is not None else None for s in scored
        ),
        "median_log10_error": _median(s.log10_error for s in scored),
        "range_contains_published": _rate(s.range_contains for s in scored),
        "median_range_width_log10": _median(s.range_width for s in scored),
    }


def summarise(scores: Sequence[CaseScore]) -> dict[str, Any]:
    """Aggregates over all cases, and split by group.

    Held-out cases are reported separately: never tune prompts, weights or calibration on them.
    Circular cases (the reference also comes from a source the tool ingests) are reported
    separately because they test grounding rather than accuracy.
    """

    def by(key: str) -> dict[str, Any]:
        groups: dict[str, list[CaseScore]] = {}
        for s in scores:
            groups.setdefault(str(getattr(s, key)) or "unknown", []).append(s)
        return {k: _group(v) for k, v in sorted(groups.items())}

    independent = [s for s in scores if not s.circular]
    return {
        "all": _group(scores),
        "independent_only": _group(independent),
        "circular_only": _group([s for s in scores if s.circular]),
        "tuning_set": _group([s for s in scores if not s.holdout]),
        "holdout_set": _group([s for s in scores if s.holdout]),
        "unreviewed_cases": sum(1 for s in scores if not s.reviewed),
        "by_geography": by("geography"),
        "by_buyer_type": by("buyer_type"),
        "by_grade": by("grade"),
    }


@dataclass
class RunMeta:
    label: str
    started: str
    cases_file: str
    included_unreviewed: bool
    skipped_unreviewed: list[str] = field(default_factory=list)
    confidentiality: str = ""
    model_note: str = ""


def _fmt(value: float | None, pct: bool = False) -> str:
    if value is None:
        return "-"
    return f"{value * 100:.0f}%" if pct else f"{value:.2f}"


def markdown_report(meta: RunMeta, scores: Sequence[CaseScore], summary: Mapping[str, Any]) -> str:
    lines = [
        f"# Accuracy run: {meta.label}",
        "",
        f"Started {meta.started} · cases file `{meta.cases_file}` · "
        f"confidentiality `{meta.confidentiality or 'default'}`",
        "",
    ]
    if meta.included_unreviewed or summary["unreviewed_cases"]:
        lines += [
            f"**Provisional:** {summary['unreviewed_cases']} of {len(scores)} cases have not been "
            "reviewed by a person. Do not quote these numbers as accuracy.",
            "",
        ]
    if meta.skipped_unreviewed:
        lines += [f"Skipped as unreviewed: {len(meta.skipped_unreviewed)} cases.", ""]
    lines += [
        "| Set | Cases | Scored | Within x2 (of all) | Median abs log10 error | Range contains |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for key, title in (
        ("all", "All"),
        ("independent_only", "Independent references"),
        ("circular_only", "Circular references"),
        ("tuning_set", "Tuning set"),
        ("holdout_set", "Held out"),
    ):
        g = summary[key]
        lines.append(
            f"| {title} | {g['cases']} | {g['scored']} | {_fmt(g['within_x2_of_all'], True)} | "
            f"{_fmt(g['median_abs_log10_error'])} | {_fmt(g['range_contains_published'], True)} |"
        )
    lines += [
        "",
        "| Case | Published | Base | log10 error | Within x2 | Range contains | Grade | Note |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in scores:
        note = s.reason or ("holdout" if s.holdout else "")
        lines.append(
            f"| {s.name} | {s.published:,.0f} | "
            f"{'-' if s.base is None else f'{s.base:,.0f}'} | {_fmt(s.log10_error)} | "
            f"{'-' if s.within_x2 is None else ('yes' if s.within_x2 else 'no')} | "
            f"{'-' if s.range_contains is None else ('yes' if s.range_contains else 'no')} | "
            f"{s.grade or '-'} | {note} |"
        )
    lines.append("")
    return "\n".join(lines)
