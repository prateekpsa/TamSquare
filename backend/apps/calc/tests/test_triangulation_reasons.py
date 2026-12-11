"""Weights without a reason and wide disagreement hidden by a weighted mean (triangulate.py)."""

from __future__ import annotations

from decimal import Decimal

from apps.calc.formulas.aggregate import BLEND_V2, blend_role
from apps.calc.grading import grade
from apps.calc.ranges import Range
from apps.calc.tests.test_engine import bottom_up, top_down
from apps.calc.triangulate import MethodOutcome, triangulate


def test_tier_d_method_records_why_it_has_no_weight() -> None:
    result = triangulate(
        [
            MethodOutcome("bottom_up", bottom_up(tier="A")),
            MethodOutcome("published", top_down(6 * 10**13, tier="D")),
        ],
        target_year=2026,
    )
    published = next(m for m in result.methods if m.method == "published")
    assert published.weight == 0
    assert published.exclusion and "tier D" in published.exclusion
    assert next(m for m in result.methods if m.method == "bottom_up").exclusion is None


def test_outlier_exclusion_reason_is_recorded() -> None:
    near = [MethodOutcome("bottom_up", bottom_up()), MethodOutcome("top_down", top_down())]
    outlier = MethodOutcome("supply_side", top_down(6 * 10**12))
    result = triangulate([*near, outlier], target_year=2026)
    out = next(m for m in result.methods if m.method == "supply_side")
    assert out.weight == 0 and out.exclusion and "more than 3" in out.exclusion
    assert not result.widened  # the two methods left agree


def test_range_spans_contributing_methods_that_disagree() -> None:
    low = MethodOutcome("bottom_up", bottom_up())  # 96M
    high = MethodOutcome("top_down", top_down(6 * 10**11))  # 90M * 10 = ~900M
    result = triangulate([low, high], target_year=2026)
    assert result.widened and any("range spans all of them" in n for n in result.notes)
    lows = [m.range.low for m in result.methods]
    highs = [m.range.high for m in result.methods]
    assert result.range.low <= min(lows) and result.range.high >= max(highs)
    # The base is still the weighted mean, and the blend.v2 node recomputes the same range.
    blend = {blend_role(m.method, m.raw_weight): [m.range] for m in result.methods}
    assert BLEND_V2.fn(blend).quantized() == result.range
    assert "methods disagree by more than 2×" in grade(result).reasons


def test_agreeing_methods_keep_the_plain_weighted_range() -> None:
    result = triangulate(
        [MethodOutcome("bottom_up", bottom_up()), MethodOutcome("top_down", top_down())],
        target_year=2026,
    )
    assert not result.widened and not result.notes


def test_blend_v2_equals_v1_when_methods_agree() -> None:
    items = {
        blend_role("a", Decimal("0.5")): [Range.of(90, 100, 110)],
        blend_role("b", Decimal("0.5")): [Range.of(95, 120, 130)],
    }
    assert BLEND_V2.fn(items) == Range.of(Decimal("92.5"), 110, 120)
