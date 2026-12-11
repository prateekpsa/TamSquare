"""MoSPI ASI quirks: 5-digit NIC codes are queried at their 4-digit class, and a year beyond the
latest release is retried without the year filter (both checked against the live API)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from apps.sources.connectors.base import RawResponse, SeriesQuery, SeriesRef
from apps.sources.connectors.mospi import MoSPIConnector

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("sources")]


def _row(indicator: str, value: str, unit: str = "-", year: str = "2024-25") -> dict[str, str]:
    return {
        "state": "All India",
        "sector": "Combined",
        "nic_code": "2821",
        "nic_description": "Manufacture of Agricultural and Forestry Machinery",
        "indicator": indicator,
        "year": year,
        "value": value,
        "unit": unit,
    }


class _Recorder:
    """Stands in for BaseConnector._get: answers by whether the request carries a year."""

    def __init__(self, with_year: list[dict[str, str]], without_year: list[dict[str, str]]):
        self.with_year, self.without_year = with_year, without_year
        self.calls: list[dict[str, str]] = []

    def __call__(self, ref: SeriesRef, *, extra_params: dict[str, str] | None = None, **kw: Any):
        params = dict(ref.params)
        self.calls.append(params)
        rows = self.with_year if "year" in params else self.without_year
        body = {"data": rows, "meta_data": {"totalPages": 1}}
        return RawResponse(
            ref=ref,
            snapshot=None,  # type: ignore[arg-type]
            content=json.dumps(body).encode(),
            http_status=200,
            page=1,
        )


def test_five_digit_code_is_queried_at_its_four_digit_class() -> None:
    connector = MoSPIConnector()
    (ref,) = connector.discover(SeriesQuery("IN", "nic_2008", "28211", 2024))
    assert dict(ref.params)["nic_code"] == "2821"
    assert ref.industry_code == "2821"


def test_four_digit_and_shorter_codes_are_unchanged() -> None:
    connector = MoSPIConnector()
    for code in ("2821", "282", "28"):
        (ref,) = connector.discover(SeriesQuery("IN", "nic_2008", code, 2024))
        assert dict(ref.params)["nic_code"] == code


def test_year_beyond_the_latest_release_falls_back_to_all_years(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connector = MoSPIConnector()
    recorder = _Recorder(with_year=[], without_year=[_row("Number of Factories", "1028")])
    monkeypatch.setattr(connector, "_get", recorder)
    (ref,) = connector.discover(SeriesQuery("IN", "nic_2008", "28211", 2026))
    assert dict(ref.params)["year"] == "2026-27"
    (raw,) = connector.fetch(ref)
    assert "year" in recorder.calls[0] and "year" not in recorder.calls[1]
    assert raw.ref.period_label == "latest"
    (draft,) = connector.normalise(raw)
    assert draft.industry_code == "2821" and str(draft.value) == "1028"
    assert draft.period_label.startswith("FY") or "2024" in draft.period_label


def test_a_published_year_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    connector = MoSPIConnector()
    recorder = _Recorder(with_year=[_row("Number of Factories", "1028")], without_year=[])
    monkeypatch.setattr(connector, "_get", recorder)
    (ref,) = connector.discover(SeriesQuery("IN", "nic_2008", "2821", 2024))
    connector.fetch(ref)
    assert len(recorder.calls) == 1
