from django.urls import path

from apps.audit.views import AuditEventListView

app_name = "audit"

urlpatterns = [path("audit-events", AuditEventListView.as_view(), name="audit-events")]
