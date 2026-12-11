"""Permission matrix: every /api/v1 endpoint × caller × confidentiality (security.md §3)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.accounts.auth.bearer import AddinRefreshToken
from apps.accounts.models import User
from apps.estimates.tests.helpers import Built, completed_estimate, industry_code, patch_background
from tests.factories import PASSWORD, DataSourceFactory, FactFactory
from tests.fixtures import csrf_token

pytestmark = pytest.mark.django_db

CALLERS = ("anonymous", "viewer", "other_analyst", "owner", "admin")
SAFE = {"get"}

# Estimate-scoped: (method, suffix, body, kind, status when allowed)
CONFIRM = {"mappings": [{"geography": "US", "system": "naics_2022", "code": "541940"}]}
SOM = {"horizon_years": 3, "share": {"low": "1", "base": "3", "high": "6"}}
ESTIMATE_ENDPOINTS: list[tuple[str, str, Any, str, int]] = [
    ("get", "", None, "read", 200),
    ("get", "/summary", None, "read", 200),
    ("get", "/sources", None, "read", 200),
    ("get", "/events", None, "read", 200),
    ("get", "/code-mappings", None, "read", 200),
    ("get", "/method-tree", None, "read", 200),
    ("get", "/calc-nodes/{node}", None, "read", 200),
    ("get", "/assumptions", None, "read", 200),
    ("post", "/code-mappings/confirm", CONFIRM, "edit", 409),  # completed: wrong state
    ("post", "/cancel", None, "edit", 409),
    ("post", "/retry", None, "edit", 409),  # completed: only a failed estimate can be retried
    ("patch", "/assumptions/{assumption}", "assumption", "edit", 200),
    (
        "put",
        "/sam-segments",
        {"segments": [{"dimension": "channel", "values": ["web"]}]},
        "edit",
        200,
    ),
    ("put", "/som-settings", SOM, "edit", 200),
]


@pytest.fixture
def world(make_user: Callable[..., User], monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    patch_background(monkeypatch)
    owner = make_user("analyst")
    industry_code()
    return {
        "users": {
            "anonymous": None,
            "viewer": make_user("viewer"),
            "other_analyst": make_user("analyst"),
            "owner": owner,
            "admin": make_user("admin"),
        },
        "owner": owner,
    }


def call(client: APIClient, method: str, path: str, body: Any = None, **extra: Any) -> Any:
    if method in SAFE:
        response = client.get(path, **extra)
    else:
        token = csrf_token(client)
        response = getattr(client, method)(
            path, body, format="json", HTTP_X_CSRFTOKEN=token, **extra
        )
    if getattr(response, "streaming", False):
        b"".join(response.streaming_content)  # type: ignore[attr-defined]
    return response


@pytest.mark.parametrize("confidentiality", ["internal", "confidential"])
@pytest.mark.parametrize("caller", CALLERS)
@pytest.mark.parametrize(
    ("method", "suffix", "body", "kind", "allowed"),
    ESTIMATE_ENDPOINTS,
    ids=[f"{m}{s}" for m, s, *_ in ESTIMATE_ENDPOINTS],
)
def test_estimate_endpoints(
    world: dict[str, Any],
    client_for: Callable[[User | None], APIClient],
    confidentiality: str,
    caller: str,
    method: str,
    suffix: str,
    body: Any,
    kind: str,
    allowed: int,
) -> None:
    built: Built = completed_estimate(world["owner"], confidentiality=confidentiality)
    path = f"/api/v1/estimates/{built.estimate.pk}" + suffix.format(
        node=built.root.pk, assumption=built.share.pk
    )
    extra: dict[str, Any] = {}
    if body == "assumption":
        body = {"range": {"low": "10", "base": "20", "high": "30"}, "rationale": "Matrix test."}
        extra["HTTP_IF_MATCH"] = '"1"'
    response = call(client_for(world["users"][caller]), method, path, body, **extra)

    hidden = confidentiality == "confidential" and caller in ("viewer", "other_analyst")
    if caller == "anonymous":
        expected = 401
    elif hidden:
        expected = 404
    elif kind == "edit" and caller in ("viewer", "other_analyst"):
        expected = 403
    else:
        expected = allowed
    assert response.status_code == expected, (caller, response.content[:300])


@pytest.mark.parametrize(
    ("method", "suffix", "body", "kind", "allowed"),
    ESTIMATE_ENDPOINTS,
    ids=[f"{m}{s}" for m, s, *_ in ESTIMATE_ENDPOINTS],
)
def test_estimate_endpoints_with_addin_bearer(
    world: dict[str, Any], method: str, suffix: str, body: Any, kind: str, allowed: int
) -> None:
    """The owner's add-in bearer token gets the same answers as the cookie, without CSRF."""
    owner = world["owner"]
    built: Built = completed_estimate(owner)
    path = f"/api/v1/estimates/{built.estimate.pk}" + suffix.format(
        node=built.root.pk, assumption=built.share.pk
    )
    extra: dict[str, Any] = {
        "HTTP_AUTHORIZATION": f"Bearer {AddinRefreshToken.for_user(owner).access_token}"
    }
    if body == "assumption":
        body = {"range": {"low": "10", "base": "20", "high": "30"}, "rationale": "Matrix test."}
        extra["HTTP_IF_MATCH"] = '"1"'
    client = APIClient(enforce_csrf_checks=True)
    if method in SAFE:
        response = client.get(path, **extra)
    else:
        response = getattr(client, method)(path, body, format="json", **extra)
    if getattr(response, "streaming", False):
        b"".join(response.streaming_content)  # type: ignore[attr-defined]
    assert response.status_code == allowed, response.content[:300]


# Global endpoints: (method, path, body, expected per caller in CALLERS order)
def _global_cases() -> list[tuple[str, str, Any, tuple[int, ...]]]:
    question = {"question": "TAM for veterinary software in the US, 2026"}
    return [
        ("get", "/api/v1/estimates", None, (401, 200, 200, 200, 200)),
        ("post", "/api/v1/estimates", question, (401, 403, 202, 202, 202)),
        ("get", "/api/v1/auth/csrf", None, (204, 204, 204, 204, 204)),
        (
            "post",
            "/api/v1/auth/login",
            {"email": "nobody@example.com", "password": "wrong-password-1"},
            (401, 401, 401, 401, 401),
        ),
        ("post", "/api/v1/auth/refresh", None, (401, 401, 401, 401, 401)),
        ("post", "/api/v1/auth/logout", None, (204, 204, 204, 204, 204)),
        # Add-in sign-in ignores the session cookie: credentials or a refresh token in the body.
        (
            "post",
            "/api/v1/auth/addin/token",
            {"email": "nobody@example.com", "password": "wrong-password-1"},
            (401, 401, 401, 401, 401),
        ),
        ("post", "/api/v1/auth/addin/refresh", {"refresh": "not-a-jwt"}, (401,) * 5),
        ("post", "/api/v1/auth/addin/refresh", {}, (400, 400, 400, 400, 400)),
        ("get", "/api/v1/auth/me", None, (401, 200, 200, 200, 200)),
        ("get", "/api/v1/sources", None, (401, 200, 200, 200, 200)),
        ("patch", "/api/v1/sources/{source}", {"enabled": False}, (401, 403, 403, 403, 200)),
        ("get", "/api/v1/snapshots/download/bad-token", None, (404, 404, 404, 404, 404)),
        ("get", "/api/v1/taxonomy/codes/search?q=veterinary", None, (401, 200, 200, 200, 200)),
        ("get", "/api/v1/taxonomy/codes/naics_2022/541940", None, (401, 200, 200, 200, 200)),
        ("get", "/api/v1/facts/{fact}", None, (401, 200, 200, 200, 200)),
        ("get", "/api/v1/facts/{fact}/snapshot", None, (401, 403, 302, 302, 302)),
        ("get", "/api/v1/audit-events", None, (401, 403, 403, 403, 200)),
        ("get", "/api/v1/users", None, (401, 403, 403, 403, 200)),
        ("get", "/api/v1/schema/", None, (401, 403, 403, 403, 200)),
    ]


GLOBAL = _global_cases()


@pytest.mark.parametrize("path", ["/api/v1/auth/login", "/api/v1/auth/addin/token"])
@pytest.mark.parametrize("caller", [c for c in CALLERS if c != "anonymous"])
def test_sign_in_with_own_credentials(
    world: dict[str, Any],
    client_for: Callable[[User | None], APIClient],
    caller: str,
    path: str,
) -> None:
    """Every role can sign in (web cookies or add-in tokens) with its own email and password."""
    user = world["users"][caller]
    credentials = {"email": user.email, "password": PASSWORD}
    response = call(client_for(user), "post", path, credentials)
    assert response.status_code == 200, (caller, response.content[:300])
    body = response.json()
    me = body if path.endswith("/login") else body["user"]
    assert me["email"] == user.email


@pytest.mark.parametrize("caller_index", range(len(CALLERS)), ids=CALLERS)
@pytest.mark.parametrize(
    ("method", "path", "body", "expected"), GLOBAL, ids=[f"{m} {p}" for m, p, *_ in GLOBAL]
)
def test_global_endpoints(
    world: dict[str, Any],
    client_for: Callable[[User | None], APIClient],
    caller_index: int,
    method: str,
    path: str,
    body: Any,
    expected: tuple[int, ...],
) -> None:
    caller = CALLERS[caller_index]
    if caller == "owner" and path.endswith("/schema/"):
        pytest.skip("same as other_analyst")
    source = DataSourceFactory.create()
    fact = FactFactory.create()
    path = path.format(source=source.slug, fact=fact.pk)
    response = call(client_for(world["users"][caller]), method, path, body)
    assert response.status_code == expected[caller_index], (caller, response.content[:300])
