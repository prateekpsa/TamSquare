"""Confidence grade A–D from source tiers, data age and method agreement.

Thresholds are configuration (settings.CALC_GRADING) to be tuned on the evaluation set.

Unanchored priors: a method that multiplies in an assumption no independent fact supports
(an agent guess, see nodes/propose_assumptions.py) is only as reliable as that guess, whatever
the tier of the official facts it also uses. Such a method is scored as `prior_tier` (C) at
best, and when every contributing method rests on a prior the grade is at most
`prior_best_grade`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from django.conf import settings

from apps.calc.triangulate import Triangulation

DEFAULTS = {
    "tier_points": {"A": "4", "B": "3", "C": "2", "D": "1", None: "2"},
    "old_data_years": 3,
    "old_data_penalty": "1",
    "divergence_penalty": "1",
    # Methods 10× or more apart: at least one rests on a wrong input, so the result is shaky
    # whatever the evidence tiers say.
    "severe_divergence_ratio": "10",
    "severe_divergence_penalty": "1",
    # Methods 100× or more apart (all methods that ran, outlier-excluded ones included): the
    # central value cannot be trusted whatever survived the filter, so the grade is D.
    "critical_divergence_ratio": "100",
    "agreement_ratio": "1.5",
    "agreement_bonus": "0.5",
    "single_method_penalty": "0.5",
    # One method has nothing to cross-check it, so the grade cannot be better than this.
    "single_method_best_grade": "B",
    # Tier a method counts as when an assumption it uses has no independent supporting fact.
    "prior_tier": "C",
    # Best grade when every contributing method rests on such an assumption.
    "prior_best_grade": "C",
    "thresholds": [("A", "3.5"), ("B", "2.5"), ("C", "1.5")],
}


@dataclass(frozen=True)
class GradeResult:
    grade: str
    score: Decimal
    reasons: tuple[str, ...]


def _config() -> dict[str, object]:
    return {**DEFAULTS, **getattr(settings, "CALC_GRADING", {})}


def _method_points(
    tier: str | None, method: str, priors: Mapping[str, Sequence[str]], cfg: dict[str, object]
) -> Decimal:
    points: dict[object, str] = cfg["tier_points"]  # type: ignore[assignment]
    value = Decimal(points.get(tier, points[None]))
    if priors.get(method):
        value = min(value, Decimal(points[str(cfg["prior_tier"])]))
    return value


def grade(result: Triangulation, priors: Mapping[str, Sequence[str]] | None = None) -> GradeResult:
    """priors: method → labels of the unanchored assumptions it uses (see module docstring)."""
    cfg = _config()
    priors = priors or {}
    contributing = [m for m in result.methods if m.weight > 0] or list(result.methods)
    # Weights of contributing methods sum to 1, so this is the weighted tier score.
    score = sum(
        (_method_points(m.tier, m.method, priors, cfg) * m.weight for m in contributing),
        Decimal(0),
    )
    reasons = [f"evidence tiers score {score:.2f}"]
    guessed = [m for m in contributing if priors.get(m.method)]
    if guessed:
        reasons.append(
            "counted as tier "
            f"{cfg['prior_tier']} at best because they rest on unanchored assumptions "
            "(no independent fact): "
            + "; ".join(
                f"{m.method.replace('_', '-')}: {', '.join(priors[m.method])[:120]}"
                for m in guessed
            )
        )
    ages = [m.age_years for m in contributing if m.age_years is not None]
    if ages and max(ages) > int(cfg["old_data_years"]):  # type: ignore[call-overload]
        score -= Decimal(cfg["old_data_penalty"])  # type: ignore[arg-type]
        reasons.append(f"data up to {max(ages)} years older than the target year")
    if result.divergence_flag:
        score -= Decimal(cfg["divergence_penalty"])  # type: ignore[arg-type]
        reasons.append("methods disagree by more than 2×")
        severe = Decimal(cfg["severe_divergence_ratio"])  # type: ignore[arg-type]
        if result.spread_ratio > severe:
            score -= Decimal(cfg["severe_divergence_penalty"])  # type: ignore[arg-type]
            reasons.append(f"methods disagree by more than {severe.normalize():f}×")
    elif len(contributing) >= 2 and result.spread_ratio <= Decimal(cfg["agreement_ratio"]):  # type: ignore[arg-type]
        score += Decimal(cfg["agreement_bonus"])  # type: ignore[arg-type]
        reasons.append("methods agree within 1.5×")
    if len(contributing) < 2:
        score -= Decimal(cfg["single_method_penalty"])  # type: ignore[arg-type]
        reasons.append("only one method contributes")
    critical = Decimal(cfg["critical_divergence_ratio"])  # type: ignore[arg-type]
    if result.spread_ratio > critical:
        reasons.append(
            f"methods span more than {critical.normalize():f}×, so the central value is "
            "unreliable (grade capped at D)"
        )
        return GradeResult("D", score, tuple(reasons))
    best, cap_reason = "A", ""
    if len(contributing) < 2:
        best, cap_reason = str(cfg["single_method_best_grade"]), "a single method cannot be"
    if guessed and len(guessed) == len(contributing) and str(cfg["prior_best_grade"]) > best:
        best = str(cfg["prior_best_grade"])  # "C" > "B": worse
        cap_reason = "every contributing method rests on an unanchored assumption, so it cannot be"
    for letter, threshold in cfg["thresholds"]:  # type: ignore[attr-defined]
        if score >= Decimal(threshold):
            if letter < best:  # "A" < "B": better than allowed
                reasons.append(f"{cap_reason} graded above {best}")
                letter = best
            return GradeResult(letter, score, tuple(reasons))
    return GradeResult("D", score, tuple(reasons))
