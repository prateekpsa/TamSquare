from django.urls import path

from apps.accounts import addin_views, views

app_name = "accounts"

urlpatterns = [
    path("csrf", views.CsrfView.as_view(), name="csrf"),
    path("login", views.LoginView.as_view(), name="login"),
    path("refresh", views.RefreshView.as_view(), name="refresh"),
    path("logout", views.LogoutView.as_view(), name="logout"),
    path("me", views.MeView.as_view(), name="me"),
    # Excel add-in bearer tokens (AD-14)
    path("addin/token", addin_views.AddinTokenView.as_view(), name="addin-token"),
    path("addin/refresh", addin_views.AddinRefreshView.as_view(), name="addin-refresh"),
]
