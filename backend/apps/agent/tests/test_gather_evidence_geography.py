"""Published market sizes are matched to the target geography on what the page says."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from apps.agent.nodes import deps, gather_evidence

SPEC = {
    "product": "coffee shop services",
    "buyer_type": "b2c",
    "geographies": ["UK"],
    "target_year": 2026,
    "currency": "GBP",
}


def _fact(pk: str, geography: str, quote: str, path: str | None = None, unit: str = "money") -> Any:
    return SimpleNamespace(
        pk=pk, geography=geography, quote=quote, extraction_path=path, unit=unit,
        label=f"market {pk}", source=SimpleNamespace(slug="published_research"),
    )  # fmt: skip


def test_only_figures_for_the_target_geography_enter_the_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found = [
        _fact(
            "uk", "GB", "The UK market was USD 5 billion in 2025.", '{"geography_scope": "country"}'
        ),
        _fact("world", "WLD", "The market was USD 90 billion.", '{"geography_scope": "worldwide"}'),
        _fact(
            "unspec",
            "UNSPEC",
            "The market was USD 9 billion.",
            '{"geography_scope": "unspecified"}',
        ),
        # Recorded before the page's geography was kept: stored as the searched geography.
        _fact("legacy", "UK", "The global market was valued at USD 9.9 billion in 2025."),
        _fact("legacy_ok", "UK", "The market was valued at USD 4 billion in 2025."),
        _fact("growth", "GB", "CAGR of 4.0%.", '{"geography_scope": "country"}', unit="percent"),
    ]
    monkeypatch.setattr(deps, "is_cancelled", lambda _id: False)

    def evidence(*, estimate: Any, requests: list[dict[str, Any]], max_pages: int) -> list[Any]:
        return found if "market_size" in requests[0]["figure_types"] else []

    monkeypatch.setattr(deps, "gather_evidence", evidence)
    output = gather_evidence.run(SimpleNamespace(pk="e"), {"spec": SPEC, "facts": []})  # type: ignore[arg-type]

    refs = {r["id"]: r["geography"] for r in output.update["facts"]}
    # The pool matches on the spec's own spelling of the geography (UK, not GB).
    assert refs["uk"] == "UK" and refs["legacy_ok"] == "UK"
    assert refs["growth"] == "UK"
    assert refs["world"] == "WLD" and refs["unspec"] == "UNSPEC" and refs["legacy"] == "WLD"
    excluded = {e["fact"]: e["reason"] for e in output.detail["published_geography_excluded"]}
    assert set(excluded) == {"world", "unspec", "legacy"}
    assert "worldwide, not UK" in excluded["world"] and "no geography stated" in excluded["unspec"]
