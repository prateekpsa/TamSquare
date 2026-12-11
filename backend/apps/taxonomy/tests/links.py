"""Test helper: store a few codes and the official links between two systems."""

from __future__ import annotations

from apps.taxonomy.models import ClassificationSystem, CodeConcordance, IndustryCode


def _code(system: str, code: str, title: str = "") -> IndustryCode:
    cls, _ = ClassificationSystem.objects.get_or_create(
        slug=system, defaults={"name": system, "version": "t", "source_url": "https://example.org"}
    )
    row, _ = IndustryCode.objects.get_or_create(
        system=cls, code=code, defaults={"title": title or code, "level": 4}
    )
    return row


def link(
    from_system: str, from_code: str, to_system: str, targets: dict[str, str], *, title: str = ""
) -> None:
    """targets: code in `to_system` -> 'exact' | 'partial'."""
    source = _code(from_system, from_code, title)
    for code, relation in targets.items():
        CodeConcordance.objects.get_or_create(
            from_code=source,
            to_code=_code(to_system, code),
            defaults={"relation": relation, "source_url": "https://example.org"},
        )
