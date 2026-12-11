"""Unanchored priors (agent guesses with no independent fact) cap the grade (grading.py)."""

from __future__ import annotations

from apps.calc.grading import grade
from apps.calc.tests.test_engine import bottom_up, top_down
from apps.calc.triangulate import MethodOutcome, triangulate


def _agreeing() -> object:
    return triangulate(
        [MethodOutcome("bottom_up", bottom_up()), MethodOutcome("top_down", top_down())],
        target_year=2024,
    )


def test_tier_a_methods_with_guessed_shares_are_not_graded_a() -> None:
    result = _agreeing()
    assert grade(result).grade == "A"  # type: ignore[arg-type]

    one = grade(result, {"top_down": ["buyer_spend_share_us"]})  # type: ignore[arg-type]
    both = grade(
        result,  # type: ignore[arg-type]
        {"top_down": ["buyer_spend_share_us"], "bottom_up": ["annual_spend_us"]},
    )
    assert one.score < grade(result).score  # type: ignore[arg-type]
    assert both.score < one.score
    # Every contributing method rests on a guess: at best C, with the reason recorded.
    assert both.grade == "C"
    assert any("counted as tier C at best" in r and "annual_spend_us" in r for r in both.reasons)
    assert any("unanchored assumption, so it cannot be graded above C" in r for r in both.reasons)


def test_anchored_methods_are_unaffected_by_other_methods_priors() -> None:
    result = triangulate(
        [MethodOutcome("bottom_up", bottom_up()), MethodOutcome("top_down", top_down())],
        target_year=2024,
    )
    assert grade(result, {}).score == grade(result).score
    assert grade(result, {"trade_flow": ["x"]}).score == grade(result).score
