"""Phase 1 gate: `manage.py build_demo_tam` end to end.

Facts come either from seeded ledger rows (--offline) or from the recorded Census cassettes
(census_cbp.yaml, census_econ.yaml) replayed with VCR record mode "none", so no test here
touches the network. A CommandError makes `manage.py` exit with status 1.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from io import StringIO
from typing import Any

import pytest
import vcr
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.calc.lineage import LineageReport, verify_lineage
from apps.estimates.management.commands import build_demo_tam
from apps.estimates.models import CalcNode, Estimate, EstimateResult, EstimateStatus, MethodRun
from apps.ledger.models import Fact
from apps.sources.connectors.base import SeriesQuery
from apps.sources.ingest import IngestResult, ingest
from apps.sources.models import DataSource
from apps.sources.tests.test_connectors import CASSETTES
from tests.factories import FactFactory

D = Decimal
pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("api_keys", "sources")]

# Replay only: an unrecorded request fails instead of reaching the live API.
replay = vcr.VCR(
    cassette_library_dir=str(CASSETTES),
    record_mode="none",
    match_on=("method", "scheme", "host", "port", "path", "query"),
    filter_query_parameters=["key", "UserID", "api_key"],
    filter_headers=["User-Agent", "Ocp-Apim-Subscription-Key", "Authorization", "X-API-Key"],
    decode_compressed_response=True,
)


def _seed(name: str, value: str, **kw: Any) -> Fact:
    slug, prefix, query = build_demo_tam.FACTS[name]
    year = int(query.year or 0)
    fact: Fact = FactFactory.create(
        source=DataSource.objects.get(slug=slug),
        series_id=f"{prefix}NAICS2017={query.industry_code}",
        geography=query.geography,
        period_label=str(year),
        period_start=date(year, 1, 1),
        period_end=date(year, 12, 31),
        value=D(value),
        **kw,
    )
    return fact


@pytest.fixture
def seeded() -> dict[str, Fact]:
    return {
        "clinics": _seed("clinics", "30000", unit="count", label="Veterinary establishments"),
        "receipts": _seed(
            "receipts", "40000000000", unit="money", currency="USD", label="Veterinary receipts"
        ),
    }


@pytest.fixture
def no_ingest(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(slug: str, query: SeriesQuery) -> IngestResult:
        raise AssertionError(f"unexpected fetch of {slug}")

    monkeypatch.setattr(build_demo_tam, "ingest", fail)


@pytest.fixture
def cassette_ingest(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """The command's real ingest, replaying the source's recorded responses."""
    fetched: list[str] = []

    def replayed(slug: str, query: SeriesQuery) -> IngestResult:
        fetched.append(slug)
        with replay.use_cassette(f"{slug}.yaml"):
            return ingest(slug, query)

    monkeypatch.setattr(build_demo_tam, "ingest", replayed)
    yield fetched


def _run(*args: str) -> str:
    out = StringIO()
    call_command("build_demo_tam", *args, stdout=out)
    return out.getvalue()


def _check_estimate(facts: dict[str, Fact]) -> tuple[Estimate, dict[str, MethodRun]]:
    estimate = Estimate.objects.get()
    assert estimate.status == EstimateStatus.COMPLETED
    assert estimate.spec and estimate.spec["demo"] is True
    runs = {r.method: r for r in MethodRun.objects.filter(estimate=estimate, revision=1)}
    assert set(runs) == {"bottom_up", "top_down"}
    for run in runs.values():
        assert run.status == "succeeded" and run.output_node is not None
        assert run.value_low <= run.value_base <= run.value_high  # type: ignore[operator]
    result = EstimateResult.objects.get(estimate=estimate, revision=1, measure="TAM")
    assert result.currency == "USD" and result.grade in {"A", "B", "C", "D"}
    assert result.value_low <= result.value_base <= result.value_high
    bases = sorted(r.value_base for r in runs.values())  # type: ignore[type-var]
    assert bases[0] <= result.value_base <= bases[1]  # type: ignore[operator]
    report = verify_lineage(estimate, 1)
    assert report.ok, report.problems
    assert report.nodes_checked == 2
    assert report.facts == {str(f.pk) for f in facts.values()}
    assert len(report.assumptions) == 3
    assert CalcNode.objects.filter(estimate=estimate, revision=1).count() == 2
    return estimate, runs


def test_offline_with_seeded_facts(seeded: dict[str, Fact], no_ingest: None) -> None:
    out = _run("--offline")

    _, runs = _check_estimate(seeded)
    bottom_up, top_down = runs["bottom_up"], runs["top_down"]
    # 30,000 clinics × 70/85/95 % × USD 2,400/4,800/9,600
    assert (bottom_up.value_low, bottom_up.value_base, bottom_up.value_high) == (
        D("50400000"),
        D("122400000"),
        D("273600000"),
    )
    # USD 40B receipts × 0.15/0.30/0.50 %
    assert (top_down.value_low, top_down.value_base, top_down.value_high) == (
        D("60000000"),
        D("120000000"),
        D("200000000"),
    )
    assert "TAM 2026:" in out and "— grade " in out
    assert "Lineage: OK — 2 nodes recomputed, 2 facts, 3 assumptions" in out


def test_cached_facts_are_used_without_fetching(seeded: dict[str, Fact], no_ingest: None) -> None:
    out = _run()

    _check_estimate(seeded)
    assert "Fetching" not in out


def test_ingest_path_replays_recorded_census_responses(cassette_ingest: list[str]) -> None:
    out = _run()

    assert cassette_ingest == ["census_cbp", "census_econ"]
    facts = {
        name: Fact.objects.get(
            source__slug=slug,
            series_id__startswith=prefix,
            series_id__endswith=f"={query.industry_code}",
            period_label=str(query.year),
        )
        for name, (slug, prefix, query) in build_demo_tam.FACTS.items()
    }
    assert facts["clinics"].value > 30_000 and facts["receipts"].currency == "USD"
    _check_estimate(facts)
    assert "Lineage: OK — 2 nodes recomputed, 2 facts, 3 assumptions" in out

    # A second run finds both facts in the ledger and fetches nothing.
    _run("--offline")
    assert cassette_ingest == ["census_cbp", "census_econ"]


def test_offline_fails_when_a_fact_is_missing(seeded: dict[str, Fact], no_ingest: None) -> None:
    seeded["receipts"].delete()

    with pytest.raises(CommandError, match="no cached census_econ fact RCPTOT:541940"):
        _run("--offline")
    assert not Estimate.objects.exists()


def test_fails_when_lineage_has_a_gap(
    seeded: dict[str, Fact], no_ingest: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def tampered(estimate: Estimate, revision: int) -> LineageReport:
        node = CalcNode.objects.get(estimate=estimate, revision=revision, key="tam.top_down")
        node.value_base += 1
        node.save(update_fields=["value_base"])
        return verify_lineage(estimate, revision)

    monkeypatch.setattr(build_demo_tam, "verify_lineage", tampered)
    out = StringIO()

    with pytest.raises(CommandError, match=r"tam\.top_down does not recompute"):
        call_command("build_demo_tam", "--offline", stdout=out)
    assert "Lineage: " in out.getvalue() and "FAILED" in out.getvalue()
