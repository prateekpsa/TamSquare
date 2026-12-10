from django.urls import path

from apps.exports import views

app_name = "exports"

urlpatterns = [
    path(
        "estimates/<uuid:estimate_id>/exports",
        views.EstimateExportCreateView.as_view(),
        name="export-create",
    ),
    path(
        "exports/download/<path:token>", views.ExportDownloadView.as_view(), name="export-download"
    ),
    path("exports/<uuid:export_id>", views.ExportDetailView.as_view(), name="export-detail"),
]
