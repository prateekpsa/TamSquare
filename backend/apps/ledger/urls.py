from django.urls import path

from apps.ledger import views

app_name = "ledger"

urlpatterns = [
    path("facts/<uuid:fact_id>", views.FactDetailView.as_view(), name="fact-detail"),
    path("facts/<uuid:fact_id>/snapshot", views.FactSnapshotView.as_view(), name="fact-snapshot"),
]
