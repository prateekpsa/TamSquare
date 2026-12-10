from django.apps import AppConfig


class EvidenceConfig(AppConfig):
    """Web evidence pipeline: search, safe fetch, extraction, validation (no models)."""

    name = "apps.evidence"
    label = "evidence"
