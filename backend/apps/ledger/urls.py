from django.urls import path

from apps.ledger import published_views, views

app_name = "ledger"

urlpatterns = [
    path(
        "published-figures",
        published_views.PublishedFiguresView.as_view(),
        name="published-figures",
    ),
    path("facts/<uuid:fact_id>", views.FactDetailView.as_view(), name="fact-detail"),
    path("facts/<uuid:fact_id>/snapshot", views.FactSnapshotView.as_view(), name="fact-snapshot"),
]
