"""Celery application. Queues: fetch, agent, exports (architecture.md §7).

On Windows run workers with --pool=solo:
    py -3.12 -m uv run celery -A config worker -Q fetch,agent,exports --pool=solo -l info
"""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

app = Celery("tamsquare")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
