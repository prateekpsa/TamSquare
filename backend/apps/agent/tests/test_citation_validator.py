"""Narrative placeholders must resolve to the revision's ledger records; no stray numbers."""

from __future__ import annotations

import pytest

from apps.accounts.models import User
from apps.agent.citation_validator import validate_narrative
from apps.agent.llm.schemas import NarrativeDraft
from apps.estimates.tests.helpers import completed_estimate
from tests.factories import FactFactory

pytestmark = pytest.mark.django_db


def check(built: object, *paragraphs: str) -> list[str]:
    estimate = built.estimate  # type: ignore[attr-defined]
    return validate_narrative(estimate, 1, NarrativeDraft(paragraphs=list(paragraphs)))


def test_valid_draft(analyst: User) -> None:
    built = completed_estimate(analyst)
    supporting = built.share.supporting_facts.get()
    assert (
        check(
            built,
            "In 2026 the market is {{result:TAM.base}} (from {{result:TAM.low}}).",
            f"Based on {{{{fact:{built.fact.pk}}}}} clinics, {{{{fact:{supporting.pk}}}}} "
            "and {{assumption:adoption_share.high}} adoption.",
        )
        == []
    )


def test_problems_are_reported(analyst: User) -> None:
    built = completed_estimate(analyst)
    unused = FactFactory.create()
    problems = check(
        built,
        "SAM is {{result:SAM.base}} and {{result:TAM.mid}}.",
        f"Unused {{{{fact:{unused.pk}}}}}; missing {{{{assumption:nope.base}}}}.",
        "It grew 12% in FY2023-24 and 2025.",
    )
    text = "\n".join(problems)
    assert "no SAM result" in text
    assert "unknown placeholder '{{result:TAM.mid}}'" in text
    assert f"fact {unused.pk} is not used" in text
    assert "unknown assumption 'nope'" in text
    assert "'12'" in text and "'24'" in text
    assert "'2025'" not in text and "'2023'" not in text
