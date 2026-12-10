"""Root pytest configuration: shared fixtures for tests/, core/ and apps/*/tests."""

import os

import pytest

pytest_plugins = ["tests.fixtures"]


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if os.environ.get("TAMSQUARE_SERVICE_TESTS") == "1":
        return
    skip = pytest.mark.skip(reason="set TAMSQUARE_SERVICE_TESTS=1 to check local services")
    for item in items:
        if "services" in item.keywords:
            item.add_marker(skip)
