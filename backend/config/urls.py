"""URL routes: /api/v1/, health checks at the site root, admin at a non-default path."""

from django.conf import settings
from django.contrib import admin
from django.urls import URLPattern, URLResolver, include, path
from drf_spectacular.views import SpectacularAPIView

from core import views as core_views
from core.permissions import IsAdminRole

api_v1: list[URLPattern | URLResolver] = [
    path("auth/", include("apps.accounts.urls")),
    path("", include("apps.accounts.user_urls")),
    path("", include("apps.audit.urls")),
    path("", include("apps.sources.urls")),
    path("", include("apps.taxonomy.urls")),
    path("", include("apps.ledger.urls")),
    path("", include("apps.estimates.urls")),
    path("", include("apps.exports.urls")),
    # OpenAPI schema: admin only (api_contracts.md §13); local dev uses the management command.
    path("schema/", SpectacularAPIView.as_view(permission_classes=[IsAdminRole]), name="schema"),
]

urlpatterns = [
    path("health/live", core_views.health_live, name="health-live"),
    path("health/ready", core_views.health_ready, name="health-ready"),
    path("api/v1/", include(api_v1)),
    path(settings.ADMIN_PATH, admin.site.urls),  # non-default path (security.md §13)
]

handler400 = "core.exceptions.json_bad_request"
handler403 = "core.exceptions.json_permission_denied"
handler404 = "core.exceptions.json_not_found"
handler500 = "core.exceptions.json_server_error"
