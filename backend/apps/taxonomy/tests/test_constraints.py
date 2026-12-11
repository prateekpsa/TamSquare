"""Each taxonomy CHECK and UNIQUE constraint rejects bad data (database_schema.md §3.2)."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.db import IntegrityError, transaction

from apps.taxonomy.models import ClassificationSystem, CodeConcordance, IndustryCode

pytestmark = pytest.mark.django_db


def _system(slug: str = "naics_2022") -> ClassificationSystem:
    return ClassificationSystem.objects.create(
        slug=slug, name=slug, version="2022", source_url="https://www.census.gov/naics/"
    )


def _code(system: ClassificationSystem, code: str, **fields: Any) -> IndustryCode:
    return IndustryCode.objects.create(
        system=system, code=code, **{"title": f"Code {code}", "level": 6, **fields}
    )


def _concordance(**fields: Any) -> CodeConcordance:
    system = _system()
    a, b = _code(system, "541940"), _code(system, "541990")
    values: dict[str, Any] = {
        "from_code": a,
        "to_code": b,
        "relation": "partial",
        "weight": Decimal("0.5"),
        "source_url": "https://www.census.gov/naics/concordances/",
    }
    for key, value in fields.items():
        values[key] = {"from": a, "to": b}.get(value, value) if key.endswith("_code") else value
    return CodeConcordance.objects.create(**values)


def _duplicate_concordance() -> None:
    first = _concordance()
    CodeConcordance.objects.create(
        from_code=first.from_code, to_code=first.to_code, relation="exact", source_url="https://x"
    )


CASES: list[tuple[str, Callable[[], object]]] = [
    ("slug", lambda: (_system(), _system())),
    ("industrycode_level_range", lambda: _code(_system(), "1", level=0)),
    ("industrycode_level_range", lambda: _code(_system(), "1", level=9)),
    ("industrycode_system_code_uniq", lambda: [_code(s := _system(), "11"), _code(s, "11")]),
    ("concordance_relation_valid", lambda: _concordance(relation="approximate")),
    ("concordance_weight_range", lambda: _concordance(weight=Decimal("0"))),
    ("concordance_weight_range", lambda: _concordance(weight=Decimal("1.000001"))),
    ("concordance_pair_uniq", _duplicate_concordance),
    ("concordance_not_self", lambda: _concordance(to_code="from")),
]


@pytest.mark.parametrize(("constraint", "build"), CASES)
def test_taxonomy_constraints_reject_bad_rows(constraint: str, build: Callable[[], object]) -> None:
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        build()


def test_valid_rows_save() -> None:
    assert _concordance(weight=None).relation == "partial"
    assert _code(ClassificationSystem.objects.get(), "54", level=2).level == 2
