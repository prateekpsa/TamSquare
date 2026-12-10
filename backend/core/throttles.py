"""Throttles (api_contracts.md §10). Rates live in settings.REST_FRAMEWORK.

Endpoint-specific limits (estimate create, edits, exports) use DRF's ScopedRateThrottle
with `throttle_scope` on the view.
"""

from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class AuthIPThrottle(AnonRateThrottle):
    """Auth endpoints, per client IP, whether or not the caller is signed in."""

    scope = "auth"

    def get_cache_key(self, request, view):  # type: ignore[no-untyped-def]
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class DefaultUserThrottle(UserRateThrottle):
    scope = "user"
