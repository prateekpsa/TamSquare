"""Formulas, unit checks, triangulation and grading (pure; no database)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from apps.calc.engine import CalcError, NodeResult, convert_node, run_formula
from apps.calc.formulas.aggregate import BLEND_V1, blend_role
from apps.calc.formulas.registry import all_formulas
from apps.calc.grading import grade
from apps.calc.ranges import Range
from apps.calc.triangulate import InsufficientEvidence, MethodOutcome, triangulate
from apps.calc.units import UnitMismatch, parse_scaled_number
from apps.calc.values import CalcValue


def fact(
    label: str,
    value: object,
    unit: str = "count",
    *,
    currency: str | None = None,
    tier: str = "A",
    year: int = 2023,
) -> CalcValue:
    return CalcValue(
        kind="fact",
        ref=f"fact-{label}",
        label=label,
        range=Range.point(value),
        unit=unit,
        currency=currency,
        tier=tier,
        period_end=date(year, 12, 31),
    )


def assumption(
    label: str,
    low: object,
    base: object,
    high: object,
    unit: str = "percent",
    currency: str | None = None,
) -> CalcValue:
    return CalcValue(
        kind="assumption",
        ref=f"asm-{label}",
        label=label,
        range=Range.of(low, base, high),
        unit=unit,
        currency=currency,
        version=1,
    )


def bottom_up(tier: str = "A") -> NodeResult:
    return run_formula(
        "bottom_up.v1",
        {
            "buyers": [fact("clinics", 30000, tier=tier)],
            "adoption_share": [assumption("adoption", 60, 80, 90)],
            "annual_spend": [assumption("spend", 3000, 4000, 6000, "money", "USD")],
        },
        key="tam.bottom_up",
        label="Bottom-up TAM",
        currency="USD",
    )


def top_down(receipts: object = 60_000_000_000, tier: str = "A") -> NodeResult:
    return run_formula(
        "top_down.v1",
        {
            "parent_market": [fact("receipts", receipts, "money", currency="USD", tier=tier)],
            "niche_share": [assumption("software share", "0.1", "0.15", "0.25")],
        },
        key="tam.top_down",
        label="Top-down TAM",
        currency="USD",
    )


def test_every_formula_is_registered_once() -> None:
    ids = set(all_formulas())
    assert {"bottom_up.v1", "top_down.v1", "supply_side.v1", "trade_flow.v1", "published.v1"} <= ids
    assert {"sam.top_down.v1", "sam.bottom_up.v1", "som.top_down.v1", "som.bottom_up.v1"} <= ids


def test_bottom_up_value_and_lineage() -> None:
    node = bottom_up()
    # 30,000 × 0.6/0.8/0.9 × 3,000/4,000/6,000
    assert node.range == Range.of(54_000_000, 96_000_000, 162_000_000)
    assert node.unit == "money" and node.currency == "USD"
    assert [role for role, _ in node.inputs] == ["buyers", "adoption_share", "annual_spend"]
    assert node.worst_tier == "A"
    assert node.oldest_period_end == date(2023, 12, 31)


def test_unit_and_currency_mismatches_are_refused() -> None:
    with pytest.raises(UnitMismatch):
        run_formula(
            "bottom_up.v1",
            {
                "buyers": [fact("money as buyers", 1, "money", currency="USD")],
                "annual_spend": [assumption("spend", 1, 2, 3, "money", "USD")],
            },
            key="k",
            label="l",
            currency="USD",
        )
    with pytest.raises(UnitMismatch):
        run_formula(
            "top_down.v1",
            {
                "parent_market": [fact("receipts", 1, "money", currency="INR")],
                "niche_share": [assumption("share", 1, 2, 3)],
            },
            key="k",
            label="l",
            currency="USD",
        )


def test_missing_and_unknown_roles_are_refused() -> None:
    with pytest.raises(CalcError, match="missing required"):
        run_formula(
            "top_down.v1",
            {"niche_share": [assumption("s", 1, 2, 3)]},
            key="k",
            label="l",
            currency="USD",
        )
    with pytest.raises(CalcError, match="unknown input roles"):
        run_formula("top_down.v1", {"made_up": []}, key="k", label="l", currency="USD")


def test_currency_conversion_is_a_traced_node() -> None:
    amount = fact("receipts", 1000, "money", currency="INR")
    rate = fact("INR→USD", "0.012", "ratio")
    node = convert_node(amount, rate, to_currency="USD", key="fx", label="Receipts in USD")
    assert node.range == Range.point(12) and node.currency == "USD"
    assert [r for r, _ in node.inputs] == ["amount", "fx_rate"]


def test_triangulation_weights_and_agreement() -> None:
    result = triangulate(
        [MethodOutcome("bottom_up", bottom_up()), MethodOutcome("top_down", top_down())],
        target_year=2026,
    )
    assert sum(m.weight for m in result.methods) == Decimal(1)
    assert result.range.low <= result.range.base <= result.range.high
    assert not result.divergence_flag  # 96M vs 90M


def test_tier_d_never_sets_the_central_value() -> None:
    a = MethodOutcome("bottom_up", bottom_up(tier="A"))
    d = MethodOutcome("top_down", top_down(tier="D"))
    result = triangulate([a, d], target_year=2026)
    weights = {m.method: m.weight for m in result.methods}
    assert weights["top_down"] == 0
    assert result.range.base == a.node.range.base
    with pytest.raises(InsufficientEvidence):
        triangulate([d], target_year=2026)


def test_divergence_flag_names_a_driver() -> None:
    result = triangulate(
        [MethodOutcome("bottom_up", bottom_up()), MethodOutcome("top_down", top_down(6 * 10**12))],
        target_year=2026,
    )
    assert result.divergence_flag  # 96M vs 9B
    assert result.divergence_driver and "method" in result.divergence_driver


def test_zero_weight_comparison_is_never_named_as_the_divergence_driver() -> None:
    result = triangulate(
        [
            MethodOutcome("bottom_up", bottom_up()),
            MethodOutcome("top_down", top_down(6 * 10**11)),
            MethodOutcome("published", top_down(6 * 10**14, tier="D")),  # far off, weight 0
        ],
        target_year=2026,
    )
    assert result.divergence_flag
    assert "published" not in (result.divergence_driver or "")


def _exclusions(result: Any) -> list[str]:
    return [n for n in result.notes if "excluded" in n]


def test_hundredfold_outlier_is_excluded_from_the_central_value(settings: Any) -> None:
    near = [MethodOutcome("bottom_up", bottom_up()), MethodOutcome("top_down", top_down())]
    outlier = MethodOutcome("supply_side", top_down(6 * 10**12))  # 9B vs 96M / 90M
    tier_d = MethodOutcome("published", top_down(6 * 10**13, tier="D"))
    result = triangulate([*near, outlier, tier_d], target_year=2026)

    weights = {m.method: m.weight for m in result.methods}
    assert weights["supply_side"] == 0 and weights["published"] == 0
    assert weights["bottom_up"] > 0 and weights["top_down"] > 0
    assert result.range == triangulate(near, target_year=2026).range
    assert result.divergence_flag  # still flagged, and the driver names the exclusion
    assert "excluded from the central value" in (result.divergence_driver or "")
    assert [m.method for m in result.methods if m.note] == ["supply_side"]
    assert result.notes and "supply-side excluded" in result.notes[0]
    # The blend.v1 node recomputes from the contributing methods and their weights.
    blend = {
        blend_role(m.method, m.raw_weight): [m.range] for m in result.methods if m.raw_weight > 0
    }
    assert BLEND_V1.fn(blend).quantized() == result.range
    # Two methods 100× apart: no way to tell which is the outlier, both stay.
    pair = triangulate([near[0], outlier], target_year=2026)
    assert all(m.weight > 0 for m in pair.methods) and not _exclusions(pair)
    # ...even when one weighs more: the heavier method may be the wrong one.
    lighter = MethodOutcome("supply_side", top_down(6 * 10**12, tier="B"))
    uneven = triangulate([near[0], lighter], target_year=2026)
    assert all(m.weight > 0 for m in uneven.methods) and not _exclusions(uneven)
    # Behind a setting.
    settings.CALC_TRIANGULATION = {"outlier_exclusion": False}
    plain = triangulate([*near, outlier], target_year=2026)
    assert all(m.weight > 0 for m in plain.methods)


def test_grades() -> None:
    agree = triangulate(
        [MethodOutcome("bottom_up", bottom_up()), MethodOutcome("top_down", top_down())],
        target_year=2024,
    )
    assert grade(agree).grade == "A"
    diverge = triangulate(
        [
            MethodOutcome("bottom_up", bottom_up(tier="C")),
            MethodOutcome("top_down", top_down(6 * 10**12, tier="C")),
        ],
        target_year=2030,
    )
    assert grade(diverge).grade == "D"
    # Tier A evidence but methods ~100× apart: not a B.
    far = triangulate(
        [MethodOutcome("bottom_up", bottom_up()), MethodOutcome("top_down", top_down(6 * 10**12))],
        target_year=2024,
    )
    result = grade(far)
    assert result.grade == "C"
    assert "methods disagree by more than 10×" in result.reasons
    # One method alone cannot be graded A, however good its evidence.
    single = triangulate([MethodOutcome("bottom_up", bottom_up())], target_year=2024)
    assert grade(single).grade == "B"
    # Methods more than 100× apart: D even though the outlier filter leaves one clean method
    # (the excluded ones still count in the spread).
    outlier = MethodOutcome("supply_side", top_down(6 * 10**13))
    wild = triangulate(
        [
            MethodOutcome("bottom_up", bottom_up()),
            MethodOutcome("top_down", top_down(6 * 10**10)),
            MethodOutcome("trade_flow", top_down(6 * 10**10)),
            outlier,
        ],
        target_year=2024,
    )
    assert wild.spread_ratio > 100
    wild_grade = grade(wild)
    assert wild_grade.grade == "D"
    assert any("more than 100×" in r and "capped at D" in r for r in wild_grade.reasons)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1.8 billion", "1800000000"),
        ("₹4,500 crore", "45000000000"),
        ("12,345", "12345"),
        ("2.5 lakh", "250000"),
    ],
)
def test_scale_words(text: str, expected: str) -> None:
    assert parse_scaled_number(text) == Decimal(expected)
