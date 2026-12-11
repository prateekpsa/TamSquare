"""The on/off switch for sources: seed `"enabled": false`, admin choices, and the agent's plan."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command

from apps.agent.nodes import deps
from apps.sources.connectors.base import SeriesQuery
from apps.sources.ingest import DisabledSource, ingest
from apps.sources.models import DataSource

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("sources")]


@pytest.fixture
def seed_with_off(tmp_path: Path, settings: object) -> str:
    """A copy of the real seed with UN Comtrade switched off."""
    data = json.loads(Path(settings.DATA_SOURCES_SEED).read_text(encoding="utf-8"))  # type: ignore[attr-defined]
    for item in data["sources"]:
        if item["slug"] == "comtrade":
            item["enabled"] = False
    seed = tmp_path / "data_sources.json"
    seed.write_text(json.dumps(data), encoding="utf-8")
    settings.DATA_SOURCES_SEED = seed  # type: ignore[attr-defined]
    return "comtrade"


def test_the_shipped_seed_switches_nothing_off() -> None:
    data = json.loads(settings.DATA_SOURCES_SEED.read_text(encoding="utf-8"))
    assert [i["slug"] for i in data["sources"] if i.get("enabled") is False] == []
    assert not DataSource.objects.filter(enabled=False).exists()


def test_sync_switches_a_seed_off_source_off_even_if_an_admin_turned_it_on(
    seed_with_off: str,
) -> None:
    DataSource.objects.filter(slug=seed_with_off).update(enabled=True)
    call_command("sync_sources", verbosity=0)
    assert DataSource.objects.get(slug=seed_with_off).enabled is False


def test_sync_leaves_other_admin_choices_alone() -> None:
    DataSource.objects.filter(slug="bea").update(enabled=False)
    call_command("sync_sources", verbosity=0)
    assert DataSource.objects.get(slug="bea").enabled is False


def test_ingest_refuses_a_disabled_source() -> None:
    DataSource.objects.filter(slug="comtrade").update(enabled=False)
    with pytest.raises(DisabledSource):
        ingest("comtrade", SeriesQuery("US", "hs_2022", "850760", 2023))


def test_agent_does_not_plan_for_disabled_sources() -> None:
    assert "comtrade" in deps.available_connectors()
    DataSource.objects.filter(slug="comtrade").update(enabled=False)
    available = deps.available_connectors()
    assert "comtrade" not in available and "census_cbp" in available
