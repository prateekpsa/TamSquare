"""factory_boy factories for tests."""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from typing import Any

import factory
from django.contrib.auth.models import Group
from django.utils import timezone

from apps.accounts.models import User
from apps.estimates.models import Estimate
from apps.ledger.models import Assumption, Fact
from apps.sources.models import DataSource, RawSnapshot

PASSWORD = "correct-horse-battery-staple-1"


class UserFactory(factory.django.DjangoModelFactory[User]):
    class Meta:
        model = User
        skip_postgeneration_save = True

    email = factory.Sequence(lambda n: f"user{n}@example.com")
    display_name = factory.Sequence(lambda n: f"User {n}")
    password = factory.django.Password(PASSWORD)

    @factory.post_generation
    def role(obj: User, create: bool, extracted: str | None, **kwargs: Any) -> None:  # noqa: N805
        if create:
            obj.groups.add(Group.objects.get_or_create(name=extracted or "viewer")[0])


class DataSourceFactory(factory.django.DjangoModelFactory[DataSource]):
    class Meta:
        model = DataSource
        django_get_or_create = ("slug",)

    slug = factory.Sequence(lambda n: f"test_source_{n}")
    name = "Test source"
    publisher = "Test publisher"
    default_tier = "A"
    licence_name = "Public domain"
    base_url = "https://api.example.org/"


class SnapshotFactory(factory.django.DjangoModelFactory[RawSnapshot]):
    class Meta:
        model = RawSnapshot

    source = factory.SubFactory(DataSourceFactory)
    request_url_redacted = "https://api.example.org/data"
    http_status = 200
    content_type = "application/json"
    content_sha256 = factory.Sequence(lambda n: hashlib.sha256(f"snap{n}".encode()).hexdigest())
    byte_size = 10
    storage_key = factory.LazyAttribute(lambda o: f"snapshots/test/{o.content_sha256}.json")
    retrieved_at = factory.LazyFunction(timezone.now)


class FactFactory(factory.django.DjangoModelFactory[Fact]):
    class Meta:
        model = Fact

    natural_key_sha256 = factory.Sequence(lambda n: hashlib.sha256(f"fact{n}".encode()).hexdigest())
    label = factory.Sequence(lambda n: f"Test fact {n}")
    value = Decimal("1000")
    unit = "count"
    period_label = "2023"
    period_start = date(2023, 1, 1)
    period_end = date(2023, 12, 31)
    geography = "US"
    source = factory.SubFactory(DataSourceFactory)
    snapshot = factory.SubFactory(SnapshotFactory, source=factory.SelfAttribute("..source"))
    extraction_method = "api_field"
    extraction_path = "/1/0"
    source_url = "https://www.example.org/data"
    tier = "A"
    retrieved_at = factory.LazyFunction(timezone.now)


class EstimateFactory(factory.django.DjangoModelFactory[Estimate]):
    class Meta:
        model = Estimate

    question = "TAM for veterinary practice-management software in the US, 2026"
    created_by = factory.SubFactory(UserFactory, role="analyst")
    target_year = 2026


class AssumptionFactory(factory.django.DjangoModelFactory[Assumption]):
    class Meta:
        model = Assumption

    estimate = factory.SubFactory(EstimateFactory)
    key = factory.Sequence(lambda n: f"assumption_{n}")
    label = "Test assumption"
    unit = "percent"
    value_low = Decimal("20")
    value_base = Decimal("30")
    value_high = Decimal("40")
    rationale = "Test rationale for the range."
    origin = "agent"
