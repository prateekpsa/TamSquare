"""run_accuracy: scoring a stored estimate and the command's outputs (graph run is stubbed)."""

from __future__ import annotations

import csv
import io
import json
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.agent.benchmark import parse_case
from apps.agent.management.commands import run_accuracy
from apps.agent.management.commands.run_accuracy import score_estimate
from apps.estimates.models import Estimate, EstimateResult
from tests.factories import EstimateFactory

pytestmark = pytest.mark.django_db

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


def make_case(**over: str):
    row = {
        "name": "us_x_2025",
        "question": "What was X in the US in 2025, in USD?",
        "expected_low": "1000",
        "expected_high": "1000",
        "currency": "USD",
        "reference_url": "https://example.org/x",
        "target_year": "2025",
        "geography": "US",
        "buyer_type": "B2B",
        "circular_with": "",
        "reviewed_by": "",
        "reviewed_on": "",
    }
    row.update(over)
    return parse_case(row)


def add_result(estimate: Estimate, base: str, currency: str = "USD", grade: str = "C") -> None:
    EstimateResult.objects.create(
        estimate=estimate,
        revision=estimate.current_revision,
        measure="TAM",
        value_low=Decimal(base) / 3,
        value_base=Decimal(base),
        value_high=Decimal(base) * 3,
        currency=currency,
        grade=grade,
    )


def test_score_estimate_reads_the_current_revision_tam() -> None:
    estimate = EstimateFactory.create(target_year=2025)
    add_result(estimate, "1500")
    s = score_estimate(make_case(), estimate)
    assert s.scored and s.within_x2 and s.range_contains and s.grade == "C"
    assert s.year_matched is True


def test_score_estimate_without_a_result_is_not_scored() -> None:
    estimate = EstimateFactory.create(target_year=2025)
    s = score_estimate(make_case(), estimate)
    assert not s.scored and s.reason == "no_result"


def test_score_estimate_flags_wrong_currency_and_wrong_year() -> None:
    estimate = EstimateFactory.create(target_year=2026)
    add_result(estimate, "1000", currency="EUR")
    s = score_estimate(make_case(), estimate)
    assert not s.scored and s.reason == "currency_mismatch:EUR"
    assert s.year_matched is False


def write_cases(path: Path, rows: list[dict[str, str]]) -> Path:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=HEADER)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in HEADER})
    return path


def case_row(name: str, base: str, **over: str) -> dict[str, str]:
    return {
        "name": name,
        "question": f"What was {name} in 2025, in USD?",
        "expected_low": base,
        "expected_high": base,
        "currency": "USD",
        "reference_url": "https://example.org",
        "target_year": "2025",
        "geography": "US",
        "buyer_type": "B2C",
        **over,
    }


def test_command_runs_cases_and_writes_json_and_markdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    csv_path = write_cases(
        tmp_path / "cases.csv",
        [case_row("good", "1000"), case_row("bad", "1000"), case_row("none", "1000")],
    )
    outcomes = {"good": "1200", "bad": "100000", "none": None}
    asked: list[str] = []

    def fake_run_question(question: str, user, confidentiality: str = "internal"):
        asked.append(confidentiality)
        name = question.split()[2]
        estimate = EstimateFactory.create(question=question, target_year=2025)
        if outcomes[name] is not None:
            add_result(estimate, outcomes[name])  # type: ignore[arg-type]
        return estimate, None

    monkeypatch.setattr(run_accuracy, "run_question", fake_run_question)
    out_dir = tmp_path / "results"
    call_command(
        "run_accuracy",
        csv=str(csv_path),
        label="unit test",
        include_unreviewed=True,
        out_dir=str(out_dir),
        stdout=io.StringIO(),
    )
    assert asked == ["internal"] * 3
    (json_file,) = out_dir.glob("*.json")
    assert json_file.name.endswith("_unit-test.json")
    payload = json.loads(json_file.read_text())
    summary = payload["summary"]["all"]
    assert (summary["cases"], summary["scored"], summary["no_result"]) == (3, 2, 1)
    assert summary["within_x2_of_all"] == pytest.approx(1 / 3, abs=1e-3)
    assert payload["summary"]["unreviewed_cases"] == 3
    assert {c["name"]: c["within_x2"] for c in payload["cases"]} == {
        "good": True,
        "bad": False,
        "none": None,
    }
    (md_file,) = out_dir.glob("*.md")
    assert "Provisional" in md_file.read_text(encoding="utf-8")


def test_command_refuses_to_run_when_nothing_is_reviewed(tmp_path: Path) -> None:
    csv_path = write_cases(tmp_path / "cases.csv", [case_row("a", "1000")])
    with pytest.raises(CommandError, match="review the rows"):
        call_command("run_accuracy", csv=str(csv_path), out_dir=str(tmp_path / "r"))


def test_command_reports_a_malformed_file_as_a_command_error(tmp_path: Path) -> None:
    csv_path = write_cases(tmp_path / "cases.csv", [case_row("a", "oops")])
    with pytest.raises(CommandError, match="expected_low"):
        call_command("run_accuracy", csv=str(csv_path), include_unreviewed=True)
