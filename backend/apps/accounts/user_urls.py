from django.urls import path

from apps.accounts import user_admin

urlpatterns = [
    path("users", user_admin.UserListCreateView.as_view(), name="users"),
    path("users/<uuid:pk>", user_admin.UserDetailView.as_view(), name="user-detail"),
]
