"""NACE Rev. 2.1 codes are translated before a Rev. 2 / ISIC source is queried (no network).

Rev. 2.1 47.63 is "Retail sale of sporting equipment"; in Rev. 2 that is 47.64, while Rev. 2
47.63 is music and video recordings. Sending "47.63" to Eurostat returned the wrong activity."""

from __future__ import annotations

import json
from typing import Any

import pytest

from apps.sources.connectors.base import RawResponse, SeriesQuery
from apps.sources.connectors.eurostat import EurostatConnector
from apps.sources.connectors.ilostat import ILOSTATConnector
from apps.sources.connectors.oecd import OECDConnector
from apps.taxonomy.nace import MAX_LINKED_CODES, linked_codes
from apps.taxonomy.tests.links import link

pytestmark = pytest.mark.django_db

# The official Rev. 2.1 → Rev. 2 correspondence of class 47.63 (Eurostat table), shortened.
LINKS_47_63 = {"45.40": "partial", "47.64": "partial", "47.91": "partial"}


def _params(ref: Any, name: str) -> list[str]:
    return [v for k, v in ref.params if k == name]


def test_linked_codes_returns_every_rev2_code_with_the_relation() -> None:
    link("nace_r2_1", "47.63", "nace_r2", LINKS_47_63, title="Retail sale of sporting equipment")
    found = linked_codes("nace_r2_1", "47.63", "nace_r2")
    assert found is not None
    assert [(c.code, c.exact) for c in found] == [
        ("45.40", False),
        ("47.64", False),
        ("47.91", False),
    ]
    assert linked_codes("nace_r2", "47.63", "nace_r2") is None  # already Rev. 2
    assert linked_codes("naics_2022", "541940", "nace_r2") is None
    assert linked_codes("nace_r2_1", "99.99", "nace_r2") == []  # no stored link: query nothing


def test_a_class_split_over_too_many_codes_is_not_queried() -> None:
    link(
        "nace_r2_1",
        "47.92",
        "nace_r2",
        {f"47.{i}": "partial" for i in range(10, 10 + MAX_LINKED_CODES + 1)},
    )
    assert linked_codes("nace_r2_1", "47.92", "nace_r2") == []


def test_eurostat_asks_for_the_rev2_codes_not_the_rev21_code() -> None:
    link("nace_r2_1", "47.63", "nace_r2", LINKS_47_63)
    (ref,) = EurostatConnector().discover(SeriesQuery("DE", "nace_r2_1", "47.63", 2022))
    codes = _params(ref, "nace_r2")
    assert "G4764" in codes and "G4540" in codes and "G4791" in codes
    assert "G4763" not in codes  # Rev. 2 47.63 is music and video recordings


def test_eurostat_without_a_stored_correspondence_queries_nothing() -> None:
    assert EurostatConnector().discover(SeriesQuery("DE", "nace_r2_1", "47.63", 2022)) == []


def _jsonstat(rows: dict[str, tuple[str, dict[str, float]]], years: list[str]) -> bytes:
    """Eurostat JSON-stat for indic ENT_NR: nace_r2 code → (label, {year: value})."""
    codes = list(rows)
    values = {}
    for i, code in enumerate(codes):
        for j, year in enumerate(years):
            if year in rows[code][1]:
                values[str(i * len(years) + j)] = rows[code][1][year]
    body = {
        "version": "2.0", "class": "dataset", "id": ["freq", "nace_r2", "indic_sbs", "geo", "time"],
        "size": [1, len(codes), 1, 1, len(years)],
        "dimension": {
            "freq": {"category": {"index": {"A": 0}, "label": {"A": "Annual"}}},
            "nace_r2": {
                "category": {
                    "index": {c: i for i, c in enumerate(codes)},
                    "label": {c: rows[c][0] for c in codes},
                }
            },
            "indic_sbs": {"category": {"index": {"ENT_NR": 0}, "label": {"ENT_NR": "Enterprises"}}},
            "geo": {"category": {"index": {"DE": 0}, "label": {"DE": "Germany"}}},
            "time": {
                "category": {
                    "index": {y: i for i, y in enumerate(years)},
                    "label": {y: y for y in years},
                }
            },
        },
        "value": values,
    }  # fmt: skip
    return json.dumps(body).encode()


def _raw(ref: Any, content: bytes) -> RawResponse:
    return RawResponse(ref=ref, snapshot=None, content=content, http_status=200)  # type: ignore[arg-type]


def test_eurostat_facts_name_the_rev2_code_and_the_correspondence() -> None:
    link("nace_r2_1", "47.63", "nace_r2", LINKS_47_63)
    (ref,) = EurostatConnector().discover(SeriesQuery("DE", "nace_r2_1", "47.63", 2022))
    content = _jsonstat(
        {
            "G4540": ("Sale of motorcycles", {"2022": 500.0}),
            "G4764": (
                "Retail sale of sporting equipment in specialised stores",
                {"2021": 4.0, "2022": 5000.0},
            ),
            "G4791": ("Retail sale via mail order houses or via Internet", {"2022": 9000.0}),
        },
        ["2021", "2022"],
    )

    drafts = EurostatConnector().normalise(_raw(ref, content))

    labels = {d.label for d in drafts}
    assert len(drafts) == 3
    sporting = next(d for d in drafts if "47.64" in d.label)
    assert (
        "NACE Rev. 2 47.64 Retail sale of sporting equipment in specialised stores"
        in sporting.label
    )
    assert "matches NACE Rev. 2.1 47.63 (partial correspondence)" in sporting.label
    assert not any("NACE Rev. 2 47.63" in lab for lab in labels)
    # facts belong to the Rev. 2 code actually queried, never to the requested 2.1 code
    assert {(d.industry_system, d.industry_code) for d in drafts} == {
        ("nace_r2", "45.40"), ("nace_r2", "47.64"), ("nace_r2", "47.91"),
    }  # fmt: skip
    assert {d.period_label for d in drafts} == {"2022"}  # one common year across the codes
    assert sporting.notes["correspondence"] == "partial"
    assert sporting.notes["requested"] == "NACE Rev. 2.1 47.63"


def test_eurostat_exact_one_to_one_link_is_labelled_exact() -> None:
    link("nace_r2_1", "62.10", "nace_r2", {"62.01": "exact"})
    (ref,) = EurostatConnector().discover(SeriesQuery("DE", "nace_r2_1", "62.10", 2022))
    content = _jsonstat({"J6201": ("Computer programming activities", {"2022": 7.0})}, ["2022"])
    (draft,) = EurostatConnector().normalise(_raw(ref, content))
    assert "matches NACE Rev. 2.1 62.10 (exact correspondence)" in draft.label
    assert (draft.industry_system, draft.industry_code) == ("nace_r2", "62.01")


def test_a_group_fallback_is_not_counted_next_to_its_own_class() -> None:
    link("nace_r2_1", "47.63", "nace_r2", {"47.64": "partial", "47.65": "partial"})
    (ref,) = EurostatConnector().discover(SeriesQuery("DE", "nace_r2_1", "47.63", 2022))
    # 47.64 has class data; 47.65 only its group 47.6 (which contains 47.64): the group is dropped
    content = _jsonstat(
        {"G4764": ("Sporting", {"2022": 5.0}), "G476": ("Group 47.6", {"2022": 50.0})}, ["2022"]
    )
    drafts = EurostatConnector().normalise(_raw(ref, content))
    assert [d.industry_code for d in drafts] == ["47.64"]


def test_oecd_and_ilostat_translate_to_isic_rev4() -> None:
    link("nace_r2_1", "47.63", "isic_r4", {"4540": "partial", "4763": "partial"})
    (oecd,) = OECDConnector().discover(SeriesQuery("FR", "nace_r2_1", "47.63", 2022))
    assert "G4763" in oecd.url and "G4540" in oecd.url  # ISIC 4763 = sporting equipment
    refs = ILOSTATConnector().discover(SeriesQuery("FR", "nace_r2_1", "47.63", 2022))
    assert {r.url.rsplit(".", 1)[1] for r in refs} == {"EC2_ISIC4_G47", "EC2_ISIC4_G45"}
    assert all(dict(r.extra)["requested"] == "NACE Rev. 2.1 47.63" for r in refs)
    assert OECDConnector().discover(SeriesQuery("FR", "nace_r2_1", "99.99", 2022)) == []


def test_other_systems_are_still_used_as_they_are() -> None:
    (ref,) = EurostatConnector().discover(SeriesQuery("GR", "isic_r4", "6201"))
    assert ("nace_r2", "J620") in ref.params
    (uk,) = EurostatConnector().discover(SeriesQuery("GB", "uk_sic_2007", "47640"))
    assert "G4764" in _params(uk, "nace_r2")
