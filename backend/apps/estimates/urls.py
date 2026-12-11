from django.urls import path

from apps.estimates import views

app_name = "estimates"

E = "estimates/<uuid:estimate_id>"

urlpatterns = [
    path("estimates", views.EstimateListCreateView.as_view(), name="estimate-list"),
    path(E, views.EstimateDetailView.as_view(), name="estimate-detail"),
    path(f"{E}/summary", views.EstimateSummaryView.as_view(), name="estimate-summary"),
    path(f"{E}/sources", views.EstimateSourcesView.as_view(), name="estimate-sources"),
    path(f"{E}/events", views.EstimateEventsView.as_view(), name="estimate-events"),
    path(f"{E}/code-mappings", views.CodeMappingListView.as_view(), name="code-mappings"),
    path(
        f"{E}/code-mappings/confirm",
        views.CodeMappingConfirmView.as_view(),
        name="code-mappings-confirm",
    ),
    path(f"{E}/cancel", views.EstimateCancelView.as_view(), name="estimate-cancel"),
    path(f"{E}/retry", views.EstimateRetryView.as_view(), name="estimate-retry"),
    path(f"{E}/method-tree", views.MethodTreeView.as_view(), name="method-tree"),
    path(f"{E}/calc-nodes/<uuid:node_id>", views.CalcNodeView.as_view(), name="calc-node"),
    path(f"{E}/assumptions", views.AssumptionListView.as_view(), name="assumptions"),
    path(
        f"{E}/assumptions/<uuid:assumption_id>",
        views.AssumptionDetailView.as_view(),
        name="assumption-detail",
    ),
    path(f"{E}/sam-segments", views.SamSegmentsView.as_view(), name="sam-segments"),
    path(f"{E}/som-settings", views.SomSettingsView.as_view(), name="som-settings"),
]
