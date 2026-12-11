"""Accuracy benchmark: case loading and the scoring rules (pure, no database)."""

from __future__ import annotations

import csv
import math
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from apps.agent.benchmark import (
    Case,
    CaseFileError,
    CaseScore,
    is_holdout,
    load_cases,
    parse_case,
    score_case,
    summarise,
)

CASES_FILE = Path(__file__).resolve().parents[3] / "data" / "benchmarks" / "cases.csv"
HEADER = [
    "name",
    "question",
    "expected_low",
    "expected_high",
    "currency",
    "reference_url",
    "target_year",
    "geography",
    "buyer_type",
    "circular_with",
    "reviewed_by",
    "reviewed_on",
]


def row(**over: str) -> dict[str, str]:
    base = {
        "name": "us_x_2025",
        "question": "What was X in 2025, in USD?",
        "expected_low": "1000",
        "expected_high": "1000",
        "currency": "usd",
        "reference_url": "https://example.org/x",
        "target_year": "2025",
        "geography": "us",
        "buyer_type": "b2b",
        "circular_with": "",
        "reviewed_by": "",
        "reviewed_on": "",
    }
    base.update(over)
    return base


def write_csv(path: Path, rows: list[dict[str, str]], header: list[str] = HEADER) -> Path:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=header, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


def case(**over: str) -> Case:
    return parse_case(row(**over))


# --- loading -----------------------------------------------------------------------------


def test_parse_normalises_case_and_codes() -> None:
    c = case()
    assert (c.currency, c.geography, c.buyer_type, c.target_year) == ("USD", "US", "B2B", 2025)
    assert c.published == Decimal(1000)
    assert not c.reviewed and not c.circular


def test_parse_accepts_commas_in_numbers_and_old_files_without_new_columns() -> None:
    c = parse_case(
        {
            "name": "n",
            "question": "q",
            "expected_low": "1,500,000",
            "expected_high": "1,500,000",
            "currency": "GBP",
            "reference_url": "https://e.org",
        }
    )
    assert c.published == Decimal(1_500_000) and c.target_year is None and c.buyer_type == ""


@pytest.mark.parametrize(
    "over",
    [
        {"expected_low": "abc"},
        {"expected_low": "0", "expected_high": "0"},
        {"expected_low": "-5", "expected_high": "-5"},
        {"expected_low": "10", "expected_high": "5"},
        {"target_year": "twenty"},
        {"target_year": "1900"},
        {"buyer_type": "B2G"},
        {"currency": ""},
        {"name": ""},
    ],
)
def test_parse_rejects_bad_rows(over: dict[str, str]) -> None:
    with pytest.raises(CaseFileError):
        case(**over)


def test_range_reference_uses_geometric_mean() -> None:
    assert case(expected_low="100", expected_high="400").published == Decimal(200)


def test_unreviewed_rows_are_skipped_unless_asked(tmp_path: Path) -> None:
    path = write_csv(
        tmp_path / "c.csv",
        [row(name="a"), row(name="b", reviewed_by="pa", reviewed_on="2026-12-11")],
    )
    cases, skipped = load_cases(path)
    assert [c.name for c in cases] == ["b"] and skipped == ["a"]
    cases, skipped = load_cases(path, include_unreviewed=True)
    assert [c.name for c in cases] == ["a", "b"] and skipped == []


def test_reviewer_without_date_is_not_reviewed(tmp_path: Path) -> None:
    path = write_csv(tmp_path / "c.csv", [row(name="a", reviewed_by="pa")])
    assert load_cases(path)[0] == []


def test_only_filters_and_rejects_unknown_names(tmp_path: Path) -> None:
    path = write_csv(tmp_path / "c.csv", [row(name="a"), row(name="b")])
    cases, _ = load_cases(path, include_unreviewed=True, only=["b"])
    assert [c.name for c in cases] == ["b"]
    with pytest.raises(CaseFileError, match="unknown"):
        load_cases(path, include_unreviewed=True, only=["zzz"])


def test_duplicate_names_and_missing_columns_are_errors(tmp_path: Path) -> None:
    with pytest.raises(CaseFileError, match="duplicate"):
        load_cases(write_csv(tmp_path / "d.csv", [row(name="a"), row(name="a")]))
    with pytest.raises(CaseFileError, match="missing columns"):
        load_cases(write_csv(tmp_path / "m.csv", [row()], header=["name", "question"]))


def test_the_real_cases_file_loads() -> None:
    cases, _ = load_cases(CASES_FILE, include_unreviewed=True)
    assert len(cases) >= 13
    assert all(c.buyer_type in ("B2B", "B2C") and c.target_year for c in cases)


# --- scoring -----------------------------------------------------------------------------


def score(
    base: str | None, low: str | None = None, high: str | None = None, **kw: object
) -> CaseScore:
    d = Decimal
    return score_case(
        case(),
        base=None if base is None else d(base),
        low=None if low is None else d(low),
        high=None if high is None else d(high),
        currency=kw.get("currency", "USD"),  # type: ignore[arg-type]
    )


def test_exact_value_has_zero_error() -> None:
    s = score("1000", "500", "2000")
    assert s.scored and s.log10_error == 0 and s.within_x2 and s.range_contains


@pytest.mark.parametrize(
    ("base", "within"),
    [("500", True), ("2000", True), ("499.99", False), ("2000.01", False), ("100", False)],
)
def test_band_is_a_factor_of_two_inclusive(base: str, within: bool) -> None:
    assert score(base).within_x2 is within


def test_log10_error_sign_and_size() -> None:
    assert score("10000").log10_error == pytest.approx(1.0)
    assert score("100").log10_error == pytest.approx(-1.0)


def test_range_must_contain_published_and_width_is_reported() -> None:
    s = score("1000", "2000", "4000")
    assert s.range_contains is False
    assert s.range_width == pytest.approx(math.log10(2))
    assert score("1000", "100", "100000").range_width == pytest.approx(3.0)


def test_wide_range_cannot_pass_on_its_own() -> None:
    s = score("10", "1", "1000000")  # range contains the published value, base is far off
    assert s.range_contains is True and s.within_x2 is False


def test_missing_result_and_currency_mismatch_are_not_scored() -> None:
    assert score(None).reason == "no_result" and not score(None).scored
    s = score("1000", currency="EUR")
    assert not s.scored and s.reason == "currency_mismatch:EUR"
    assert score("0").reason == "non_positive_result"


def test_year_match_is_recorded() -> None:
    kw = dict(base=Decimal(1), low=None, high=None, currency="USD")
    assert score_case(case(), estimate_year=2025, **kw).year_matched is True  # type: ignore[arg-type]
    assert score_case(case(), estimate_year=2026, **kw).year_matched is False  # type: ignore[arg-type]
    assert score_case(case(), estimate_year=None, **kw).year_matched is None  # type: ignore[arg-type]


@given(
    published=st.integers(min_value=1, max_value=10**12),
    num=st.integers(min_value=1, max_value=1000),
    den=st.integers(min_value=1, max_value=1000),
)
def test_within_band_iff_ratio_between_half_and_two(published: int, num: int, den: int) -> None:
    c = case(expected_low=str(published), expected_high=str(published))
    base = Decimal(published) * Decimal(num) / Decimal(den)
    s = score_case(c, base=base, low=None, high=None, currency="USD")
    assert s.within_x2 == (Fraction(1, 2) <= Fraction(num, den) <= 2)
    assert s.log10_error == pytest.approx(math.log10(num / den), abs=1e-6)


# --- holdout and summary -------------------------------------------------------------------


def test_holdout_is_stable_and_about_one_in_five() -> None:
    names = [f"case_{i}" for i in range(2000)]
    assert [is_holdout(n) for n in names] == [is_holdout(n) for n in names]
    share = sum(is_holdout(n) for n in names) / len(names)
    assert 0.15 < share < 0.25


def mk(name: str, base: str | None, **over: str) -> CaseScore:
    c = case(name=name, **over)
    return score_case(
        c,
        base=None if base is None else Decimal(base),
        low=None,
        high=None,
        currency="USD",
        grade="C",
    )


def test_summary_counts_no_result_as_a_miss_for_the_overall_rate() -> None:
    scores = [mk("a", "1000"), mk("b", "1100"), mk("c", "9000"), mk("d", None)]
    g = summarise(scores)["all"]
    assert (g["cases"], g["scored"], g["no_result"]) == (4, 3, 1)
    assert g["within_x2_of_scored"] == pytest.approx(2 / 3, abs=1e-3)
    assert g["within_x2_of_all"] == pytest.approx(0.5)


def test_summary_separates_circular_holdout_and_groups() -> None:
    scores = [
        mk("a", "1000", geography="US"),
        mk("b", "1000", geography="GB", circular_with="Eurostat"),
    ]
    s = summarise(scores)
    assert s["circular_only"]["cases"] == 1 and s["independent_only"]["cases"] == 1
    assert set(s["by_geography"]) == {"GB", "US"}
    assert s["tuning_set"]["cases"] + s["holdout_set"]["cases"] == 2
    assert s["unreviewed_cases"] == 2


def test_summary_of_nothing_does_not_divide_by_zero() -> None:
    g = summarise([])["all"]
    assert g["cases"] == 0 and g["median_abs_log10_error"] is None
