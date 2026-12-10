"""Builders on tiny inputs, the loader, keyword-search fallback and the API."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.taxonomy.builders import (
    identity_concordance,
    isic_codes,
    nace_codes,
    nic_from_isic,
    write_codes,
    write_concordance,
)
from apps.taxonomy.models import CodeConcordance, IndustryCode
from apps.taxonomy.services import search_codes

ISIC_TXT = """"Code","Description"
"M","Professional, scientific and technical activities"
"75","Veterinary activities"
"750","Veterinary activities"
"7500","Veterinary activities"
"J","Information and communication"
"62","Computer programming, consultancy and related activities"
"620","Computer programming, consultancy and related activities"
"6201","Computer programming activities"
"""


def test_isic_and_nic_builders(tmp_path: Path) -> None:
    path = tmp_path / "isic.txt"
    path.write_text(ISIC_TXT, encoding="utf-8")
    rows = isic_codes(path)
    by_code = {r.code: r for r in rows}
    assert by_code["75"].parent == "M" and by_code["75"].level == 2
    assert by_code["7500"].parent == "750" and by_code["7500"].level == 4
    nic = nic_from_isic(rows)
    assert [r.code for r in nic] == [r.code for r in rows]
    links = identity_concordance(nic)
    assert {(c.from_code, c.to_code) for c in links} >= {("7500", "7500"), ("62", "62")}
    assert all(c.from_code != "M" for c in links)  # sections are not linked


def test_nace_codes_use_official_notation(tmp_path: Path) -> None:
    path = tmp_path / "nace.tsv"
    path.write_text(
        "C\tManufacturing\nC10\tFood\nC101\tMeat\nC1011\tProcessing of meat\nTOTAL\tAll\n",
        encoding="utf-8",
    )
    assert [(r.code, r.parent, r.level) for r in nace_codes(path)] == [
        ("C", "", 1),
        ("10", "C", 2),
        ("10.1", "10", 3),
        ("10.11", "10.1", 4),
    ]


@pytest.fixture
def loaded(db: None, tmp_path: Path, settings: Any) -> None:
    src = tmp_path / "isic.txt"
    src.write_text(ISIC_TXT, encoding="utf-8")
    rows = isic_codes(src)
    root = tmp_path / "taxonomy"
    write_codes(root / "isic_r4" / "codes.csv", rows)
    write_codes(root / "nic_2008" / "codes.csv", nic_from_isic(rows))
    write_concordance(root / "concordances" / "nic_2008__isic_r4.csv", identity_concordance(rows))
    settings.TAXONOMY_DATA_DIR = root
    call_command("load_taxonomy", "--system", "isic_r4", "--system", "nic_2008", verbosity=0)
    call_command("load_taxonomy", "--system", "isic_r4", "--system", "nic_2008", verbosity=0)


def test_loader_is_idempotent_and_links_parents(loaded: None) -> None:
    assert IndustryCode.objects.filter(system__slug="isic_r4").count() == 8
    vet = IndustryCode.objects.get(system__slug="nic_2008", code="7500")
    assert vet.parent is not None and vet.parent.code == "750"
    assert CodeConcordance.objects.filter(from_code=vet, to_code__code="7500").count() == 1


def test_keyword_search_works_without_embeddings(loaded: None) -> None:
    matches = search_codes("veterinary", system="isic_r4")
    assert matches and matches[0].method == "text"
    assert {m.code.code for m in matches} >= {"7500"}


def test_code_endpoints(
    loaded: None, viewer: User, client_for: Callable[[User | None], APIClient]
) -> None:
    client = client_for(viewer)
    detail = client.get("/api/v1/taxonomy/codes/nic_2008/7500").json()
    assert detail["parent"]["code"] == "750"
    assert detail["concordances"][0]["system"] == "isic_r4"
    found = client.get("/api/v1/taxonomy/codes/search?q=computer&system=isic_r4").json()
    assert "6201" in {r["code"] for r in found["results"]}
    bad = client.get("/api/v1/taxonomy/codes/search?q=x&system=nope")
    assert bad.status_code == 400
    assert client_for(None).get("/api/v1/taxonomy/codes/nic_2008/7500").status_code == 401
