"""Database-level UNIQUE constraints on users (database_schema.md §3.1)."""

from __future__ import annotations

import uuid

import pytest
from django.db import IntegrityError, transaction

from tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_entra_object_id_is_unique() -> None:
    oid = uuid.uuid4()
    UserFactory.create(entra_object_id=oid)
    with pytest.raises(IntegrityError, match="entra_object_id"), transaction.atomic():
        UserFactory.create(entra_object_id=oid)


def test_many_users_without_entra_object_id() -> None:
    UserFactory.create_batch(2, entra_object_id=None)
