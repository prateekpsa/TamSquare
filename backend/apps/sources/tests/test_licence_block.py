"""Sources whose licence we do not hold stay switched off (build_plan.md, Phase 1 open items)."""

from __future__ import annotations

import json

import pytest
from django.conf import settings
from django.core.management import call_command

from apps.agent.nodes import deps
from apps.sources.connectors.base import SeriesQuery
from apps.sources.ingest import DisabledSource, ingest
from apps.sources.models import DataSource

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("sources")]

BLOCKED = ("adzuna", "comtrade")


def _seed() -> dict[str, dict]:  # type: ignore[type-arg]
    data = json.loads(settings.DATA_SOURCES_SEED.read_text(encoding="utf-8"))
    return {item["slug"]: item for item in data["sources"]}


def test_seed_blocks_exactly_the_sources_without_a_commercial_licence() -> None:
    blocked = {slug for slug, item in _seed().items() if item.get("enabled") is False}
    assert blocked == set(BLOCKED)
    for slug in BLOCKED:
        assert _seed()[slug]["disabled_reason"]


def test_sync_switches_blocked_sources_off() -> None:
    assert not DataSource.objects.filter(slug__in=BLOCKED, enabled=True).exists()
    assert DataSource.objects.filter(enabled=True).exclude(slug__in=BLOCKED).exists()


def test_sync_overrides_an_admin_who_re_enables_a_blocked_source() -> None:
    DataSource.objects.filter(slug="comtrade").update(enabled=True)
    call_command("sync_sources", verbosity=0)
    assert DataSource.objects.get(slug="comtrade").enabled is False


def test_sync_leaves_other_admin_choices_alone() -> None:
    DataSource.objects.filter(slug="bea").update(enabled=False)
    call_command("sync_sources", verbosity=0)
    assert DataSource.objects.get(slug="bea").enabled is False


@pytest.mark.parametrize("slug", BLOCKED)
def test_ingest_refuses_a_blocked_source(slug: str) -> None:
    with pytest.raises(DisabledSource):
        ingest(slug, SeriesQuery("US", "hs_2022", "850760", 2023))


def test_agent_does_not_plan_for_disabled_sources() -> None:
    available = deps.available_connectors()
    assert "census_cbp" in available
    assert not set(BLOCKED) & available
