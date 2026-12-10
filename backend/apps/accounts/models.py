"""Custom user model (database_schema.md §3.1).

Sign-in is local (email + password) until Entra ID is added; `entra_object_id` is kept so SSO
users can be linked later without a schema change (ADR AD-13).
"""

from __future__ import annotations

import uuid
from typing import Any, ClassVar

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import Group, PermissionsMixin
from django.db import models, transaction

from core.models import CIEmailField
from core.roles import ADMIN, VIEWER


class UserManager(BaseUserManager["User"]):
    use_in_migrations = True

    @transaction.atomic
    def create_user(
        self,
        email: str,
        password: str | None = None,
        *,
        display_name: str = "",
        role: str = VIEWER,
        **extra: Any,
    ) -> User:
        if not email:
            raise ValueError("email is required")
        email = self.normalize_email(email).strip()
        user = self.model(email=email, display_name=display_name or email.split("@")[0], **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        group, _ = Group.objects.get_or_create(name=role)
        user.groups.add(group)
        return user

    def create_superuser(self, email: str, password: str | None = None, **extra: Any) -> User:
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        return self.create_user(email, password, role=ADMIN, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = CIEmailField(unique=True, max_length=254)
    display_name = models.CharField(max_length=200)
    entra_object_id = models.UUIDField(unique=True, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects: ClassVar[UserManager] = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = ["display_name"]

    class Meta:
        ordering = ("email",)

    def __str__(self) -> str:
        return str(self.email)
