"""Report narrative: store validated drafts and render them to sanitised HTML.

The stored template keeps the placeholders (`{{result:TAM.base}}` …). Rendering escapes the
prose, replaces each placeholder with `<span data-ref="result:TAM.base">USD 412M</span>`
formatted from the stored EstimateResult / Fact / Assumption of that revision, and passes the
result through an nh3 allow-list (security.md §8), so the HTML can never carry markup the LLM
wrote.
"""

from __future__ import annotations

import html
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

import nh3
from django.db import transaction

from apps.agent.citation_validator import PLACEHOLDER, Ref, parse_ref, validate_narrative
from apps.agent.llm.schemas import NarrativeDraft
from apps.estimates import events
from apps.estimates.models import CalcInput, Estimate, EstimateResult, Narrative
from apps.ledger.models import Assumption, AssumptionHistory, Fact

ALLOWED_TAGS = {"p", "span", "strong", "em"}
ALLOWED_ATTRIBUTES = {"span": {"data-ref"}}
UNAVAILABLE = "n/a"


class NarrativeInvalid(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


# --- Number formatting ---------------------------------------------------------------------


def _significant(value: Decimal) -> str:
    """About three significant figures, trailing zeros removed, thousands separated."""
    magnitude = abs(value)
    places = 0 if magnitude >= 100 else 1 if magnitude >= 10 else 2
    rounded = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)
    text = f"{rounded:,f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _compact(value: Decimal) -> str:
    magnitude = abs(value)
    for threshold, suffix in ((10**12, "T"), (10**9, "B"), (10**6, "M"), (10**3, "K")):
        if magnitude >= threshold:
            return _significant(value / threshold) + suffix
    return _significant(value)


def format_value(value: Decimal, unit: str, currency: str | None = None) -> str:
    """USD 412M, 35%, 34,512 — readable forms of stored values."""
    if unit == "money":
        return f"{currency or ''} {_compact(value)}".strip()
    if unit == "percent":
        return f"{_significant(value)}%"
    if unit == "ratio":
        return _significant(value)
    if abs(value) >= 10**6:
        return _compact(value)
    return f"{value.quantize(Decimal(1), rounding=ROUND_HALF_EVEN):,f}"


# --- Placeholder resolution ----------------------------------------------------------------


def _range_value(obj: Any, field: str | None) -> Decimal:
    return Decimal(getattr(obj, f"value_{field or 'base'}"))


class _Resolver:
    """Looks up the stored values for one estimate revision (cached per render)."""

    def __init__(self, estimate: Estimate, revision: int) -> None:
        self.estimate = estimate
        self.revision = revision
        self.results = {
            r.measure: r
            for r in EstimateResult.objects.filter(estimate=estimate, revision=revision)
        }
        self._assumptions: dict[str, Any] = {}

    def text(self, ref: Ref) -> str:
        if ref.kind == "result":
            result = self.results.get(ref.target)
            if result is None:
                return UNAVAILABLE
            return format_value(_range_value(result, ref.field), "money", result.currency)
        if ref.kind == "fact":
            fact = Fact.objects.filter(pk=ref.target).first()
            if fact is None:
                return UNAVAILABLE
            return format_value(fact.value, fact.unit, fact.currency)
        values = self._assumption(ref.target)
        if values is None:
            return UNAVAILABLE
        assumption, source = values
        return format_value(_range_value(source, ref.field), assumption.unit, assumption.currency)

    def _assumption(self, key: str) -> Any:
        if key not in self._assumptions:
            assumption = Assumption.objects.filter(estimate=self.estimate, key=key).first()
            found: Any = None
            if assumption is not None:
                found = (assumption, assumption)
                version = (
                    CalcInput.objects.filter(
                        node__estimate=self.estimate,
                        node__revision=self.revision,
                        assumption=assumption,
                    )
                    .values_list("assumption_version", flat=True)
                    .first()
                )
                if version is not None and version != assumption.version:
                    history = AssumptionHistory.objects.filter(
                        assumption=assumption, version=version
                    ).first()
                    if history is not None:
                        found = (assumption, history)
            self._assumptions[key] = found
        return self._assumptions[key]


# --- Rendering -----------------------------------------------------------------------------


def _paragraph_html(paragraph: str, resolver: _Resolver) -> str:
    parts: list[str] = []
    position = 0
    for match in PLACEHOLDER.finditer(paragraph):
        parts.append(html.escape(paragraph[position : match.start()]))
        ref = parse_ref(match.group(1))
        if ref is None:
            parts.append(UNAVAILABLE)
        else:
            parts.append(
                f'<span data-ref="{html.escape(ref.raw)}">{html.escape(resolver.text(ref))}</span>'
            )
        position = match.end()
    parts.append(html.escape(paragraph[position:]))
    return f"<p>{''.join(parts).strip()}</p>"


def sanitise(fragment: str) -> str:
    return nh3.clean(
        fragment,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        link_rel=None,
        strip_comments=True,
    )


def render_html(estimate: Estimate, revision: int, template_text: str) -> str:
    resolver = _Resolver(estimate, revision)
    paragraphs = [p.strip() for p in template_text.split("\n\n") if p.strip()]
    return sanitise("".join(_paragraph_html(p, resolver) for p in paragraphs))


def narrative_html(narrative: Narrative) -> str:
    return render_html(narrative.estimate, narrative.revision, narrative.template_text)


def store_narrative(
    estimate: Estimate, revision: int, draft: NarrativeDraft, *, model_name: str
) -> Narrative:
    """Validate the draft and store it (validated=True); raise NarrativeInvalid otherwise.

    Publishes `narrative_ready`. Regeneration on failure (at most twice) is the agent's job.
    """
    problems = validate_narrative(estimate, revision, draft)
    if problems:
        raise NarrativeInvalid(problems)
    template = "\n\n".join(p.strip() for p in draft.paragraphs)
    with transaction.atomic():
        narrative, _ = Narrative.objects.update_or_create(
            estimate=estimate,
            revision=revision,
            defaults={
                "template_text": template,
                "validated": True,
                "stale": False,
                "model_name": model_name[:100],
            },
        )
        events.publish(estimate.pk, "narrative_ready", {"revision": revision})
    return narrative
