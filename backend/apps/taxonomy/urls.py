from django.urls import path

from apps.taxonomy import views

app_name = "taxonomy"

urlpatterns = [
    path("taxonomy/codes/search", views.CodeSearchView.as_view(), name="code-search"),
    path(
        "taxonomy/codes/<slug:system>/<str:code>",
        views.CodeDetailView.as_view(),
        name="code-detail",
    ),
]
