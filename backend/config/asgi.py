"""ASGI entry point (needed for Server-Sent Events).

Run locally:  py -3.12 -m uv run uvicorn config.asgi:application --reload --port 8000
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

application = get_asgi_application()
