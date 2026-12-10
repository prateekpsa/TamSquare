"""Error envelope, request IDs, body limit, security headers, health checks."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable

import pytest
from django.test import Client
from rest_framework.test import APIClient

from apps.accounts.models import User
from core.decimal_utils import quantize, to_api, to_decimal
from tests.fixtures import csrf_token

pytestmark = pytest.mark.django_db


def test_unknown_url_returns_json_404_envelope() -> None:
    response = Client().get("/no/such/page")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert "request_id" in error


def test_request_id_is_echoed_when_valid_and_replaced_when_not() -> None:
    rid = str(uuid.uuid4())
    assert Client().get("/health/live", HTTP_X_REQUEST_ID=rid)["X-Request-ID"] == rid
    bad = Client().get("/health/live", HTTP_X_REQUEST_ID="<script>")["X-Request-ID"]
    assert bad != "<script>"
    uuid.UUID(bad)


def test_health_live_and_ready() -> None:
    assert Client().get("/health/live").json() == {"status": "ok"}
    ready = Client().get("/health/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ok"}  # no component details


def test_security_headers_present() -> None:
    response = Client().get("/health/live")
    assert "frame-ancestors 'none'" in response["Content-Security-Policy"]
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in response["Permissions-Policy"]
    assert response["X-Frame-Options"] == "DENY"


def test_body_over_64kb_is_rejected_with_413(analyst: User) -> None:
    client = APIClient(enforce_csrf_checks=True)
    token = csrf_token(client)
    big = json.dumps({"email": analyst.email, "password": "x" * (70 * 1024)})
    response = client.post(
        "/api/v1/auth/login", big, content_type="application/json", HTTP_X_CSRFTOKEN=token
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_validation_errors_use_the_envelope(analyst: User) -> None:
    client = APIClient(enforce_csrf_checks=True)
    token = csrf_token(client)
    response = client.post(
        "/api/v1/auth/login", {"email": "not-an-email"}, format="json", HTTP_X_CSRFTOKEN=token
    )
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert set(error["details"]) == {"email", "password"}


def test_malformed_json_is_a_validation_error(db: None) -> None:
    client = APIClient(enforce_csrf_checks=True)
    token = csrf_token(client)
    response = client.post(
        "/api/v1/auth/login", "{not json", content_type="application/json", HTTP_X_CSRFTOKEN=token
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"


def test_admin_only_endpoint_hides_from_viewers(
    viewer: User, client_for: Callable[[User | None], APIClient]
) -> None:
    response = client_for(viewer).get("/api/v1/audit-events")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1,234.5", "1234.500000"), (12, "12.000000"), (0.1, "0.100000"), ("1e3", "1000.000000")],
)
def test_decimal_helpers(value: object, expected: str) -> None:
    assert to_api(to_decimal(value)) == expected


def test_decimal_rejects_non_numbers() -> None:
    with pytest.raises(ValueError):
        to_decimal("abc")
    with pytest.raises(TypeError):
        to_decimal(True)
    with pytest.raises(ValueError):
        to_decimal("NaN")
    assert str(quantize(to_decimal("1.0000005"))) == "1.000000"
