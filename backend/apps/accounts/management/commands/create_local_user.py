"""Create or update a local sign-in user with a role.

    python manage.py create_local_user --email you@company.com --name "Your Name" --role admin

The password is asked for interactively (never pass it on the command line, where it would
land in shell history). For scripts, set TAMSQUARE_NEW_USER_PASSWORD in the environment.
"""

from __future__ import annotations

import getpass
import os
from typing import Any

from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from apps.accounts.models import User
from apps.audit.services import record_event
from core.roles import ADMIN, ROLES


class Command(BaseCommand):
    help = "Create or update a local sign-in user and set their role."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", default="")
        parser.add_argument("--role", choices=ROLES, default="viewer")
        parser.add_argument(
            "--keep-password",
            action="store_true",
            help="Update name/role of an existing user without changing the password.",
        )

    def _password(self, user: User) -> str:
        from_env = os.environ.get("TAMSQUARE_NEW_USER_PASSWORD")
        if from_env:
            password = from_env
        else:
            password = getpass.getpass("Password: ")
            if password != getpass.getpass("Password (again): "):
                raise CommandError("Passwords do not match.")
        try:
            validate_password(password, user)
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        return password

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        email = User.objects.normalize_email(options["email"]).strip()
        role = options["role"]
        user = User.objects.filter(email=email).first()
        created = user is None
        if user is None:
            user = User(email=email, display_name=options["name"] or email.split("@")[0])
        elif options["name"]:
            user.display_name = options["name"]
        if created or not options["keep_password"]:
            user.set_password(self._password(user))
        user.is_staff = role == ADMIN
        user.save()
        user.groups.set([Group.objects.get_or_create(name=role)[0]])
        record_event(
            "user.created" if created else "user.updated",
            "user",
            str(user.pk),
            data={"role": role},
        )
        verb = "Created" if created else "Updated"
        self.stdout.write(self.style.SUCCESS(f"{verb} {email} with role {role}."))
