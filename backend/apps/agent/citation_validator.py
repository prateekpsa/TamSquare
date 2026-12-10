"""Citation validator for report narratives (architecture.md §2, security.md §7.3).

The LLM writes prose; numbers enter only as placeholders that resolve to ledger records of the
same revision:

    {{result:TAM.base}}  {{result:SAM.low}}  {{fact:<uuid>}}  {{assumption:<key>.base}}

`validate_narrative()` returns a list of problems (empty = valid). The agent regenerates the
draft (at most twice) when problems are found; only valid drafts are stored.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

from apps.agent.llm.schemas import NarrativeDraft
from apps.estimates.models import CalcInput, Estimate, EstimateResult
from apps.ledger.models import Assumption

PLACEHOLDER = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")
_RESULT = re.compile(r"^result:(TAM|SAM|SOM)\.(low|base|high)$")
_FACT = re.compile(r"^fact:([0-9a-fA-F-]{36})$")
_ASSUMPTION = re.compile(r"^assumption:([a-z][a-z0-9_]{0,99})\.(low|base|high)$")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_YEAR = re.compile(r"^(19|20)\d{2}$")


@dataclass(frozen=True)
class Ref:
    kind: str  # result | fact | assumption
    target: str  # measure, fact id or assumption key
    field: str | None  # low | base | high (None for facts)
    raw: str  # normalised text inside the braces, used as data-ref


def parse_ref(text: str) -> Ref | None:
    """Parse the inside of a placeholder; None when it is not a valid reference."""
    raw = text.strip()
    if m := _RESULT.match(raw):
        return Ref("result", m.group(1), m.group(2), raw)
    if m := _FACT.match(raw):
        try:
            fact_id = str(uuid.UUID(m.group(1)))
        except ValueError:
            return None
        return Ref("fact", fact_id, None, f"fact:{fact_id}")
    if m := _ASSUMPTION.match(raw):
        return Ref("assumption", m.group(1), m.group(2), raw)
    return None


def revision_fact_ids(estimate: Estimate, revision: int) -> set[str]:
    """Facts the revision used: direct calculation inputs and the supporting facts of the
    assumptions it used."""
    inputs = CalcInput.objects.filter(node__estimate=estimate, node__revision=revision)
    direct = inputs.filter(fact__isnull=False).values_list("fact_id", flat=True)
    assumption_ids = inputs.filter(assumption__isnull=False).values_list("assumption_id")
    supporting = Assumption.supporting_facts.through.objects.filter(
        assumption_id__in=assumption_ids
    ).values_list("fact_id", flat=True)
    return {str(f) for f in direct} | {str(f) for f in supporting}


def _paragraphs(draft: NarrativeDraft | Any) -> list[str]:
    if isinstance(draft, NarrativeDraft):
        return list(draft.paragraphs)
    if isinstance(draft, str):
        return [p for p in draft.split("\n\n") if p.strip()]
    return list(draft)


def stray_numbers(text: str) -> list[str]:
    """Digits outside placeholders, except stand-alone 4-digit years."""
    bare = PLACEHOLDER.sub(" ", text)
    return [n for n in _NUMBER.findall(bare) if not _YEAR.match(n)]


def validate_narrative(
    estimate: Estimate, revision: int, draft: NarrativeDraft | list[str] | str
) -> list[str]:
    """Return every problem found; an empty list means the draft may be stored."""
    problems: list[str] = []
    paragraphs = _paragraphs(draft)
    if not paragraphs:
        return ["the narrative is empty"]

    measures = set(
        EstimateResult.objects.filter(estimate=estimate, revision=revision).values_list(
            "measure", flat=True
        )
    )
    keys = set(Assumption.objects.filter(estimate=estimate).values_list("key", flat=True))
    used_facts: set[str] | None = None

    for number, paragraph in enumerate(paragraphs, start=1):
        if "{{" in PLACEHOLDER.sub("", paragraph) or "}}" in PLACEHOLDER.sub("", paragraph):
            problems.append(f"paragraph {number}: unbalanced placeholder braces")
        for match in PLACEHOLDER.finditer(paragraph):
            ref = parse_ref(match.group(1))
            if ref is None:
                problems.append(f"paragraph {number}: unknown placeholder {match.group(0)!r}")
            elif ref.kind == "result" and ref.target not in measures:
                problems.append(
                    f"paragraph {number}: {ref.raw} has no {ref.target} result in "
                    f"revision {revision}"
                )
            elif ref.kind == "assumption" and ref.target not in keys:
                problems.append(f"paragraph {number}: unknown assumption {ref.target!r}")
            elif ref.kind == "fact":
                if used_facts is None:
                    used_facts = revision_fact_ids(estimate, revision)
                if ref.target not in used_facts:
                    problems.append(
                        f"paragraph {number}: fact {ref.target} is not used by revision {revision}"
                    )
        for stray in stray_numbers(paragraph):
            problems.append(f"paragraph {number}: number {stray!r} outside a placeholder")
    return problems
