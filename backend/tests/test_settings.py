"""Phase 0 guards on the settings skeleton."""

from django.conf import settings


def test_api_has_no_default_allow() -> None:
    # security.md §3: every view must opt in to access explicitly.
    assert settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"] == [
        "rest_framework.permissions.IsAuthenticated"
    ]


def test_request_body_limit_is_64kb() -> None:
    assert settings.DATA_UPLOAD_MAX_MEMORY_SIZE == 64 * 1024


def test_admin_is_not_on_default_path() -> None:
    assert settings.ADMIN_PATH.strip("/") != "admin"


def test_database_is_postgres() -> None:
    assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"
