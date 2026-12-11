"""Create the three role groups (api_contracts.md §3)."""

from django.db import migrations

ROLES = ("viewer", "analyst", "admin")


def create_roles(apps, schema_editor):
    group = apps.get_model("auth", "Group").objects.using(schema_editor.connection.alias)
    for name in ROLES:
        group.get_or_create(name=name)


def remove_roles(apps, schema_editor):
    apps.get_model("auth", "Group").objects.using(schema_editor.connection.alias).filter(
        name__in=ROLES
    ).delete()


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]

    operations = [migrations.RunPython(create_roles, remove_roles)]
