"""App config for django.contrib.admin using TamAdminSite (core/admin_site.py).

Kept separate from admin_site.py: INSTALLED_APPS imports this module before models are ready,
so it must not import forms or models.
"""

from django.contrib.admin.apps import AdminConfig


class TamAdminConfig(AdminConfig):
    default_site = "core.admin_site.TamAdminSite"
