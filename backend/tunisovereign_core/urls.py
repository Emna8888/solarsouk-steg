from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from . import auth

urlpatterns = [
    path("auth/register/", auth.RegisterView.as_view()),
    path("auth/login/", auth.LoginView.as_view()),
    path("auth/refresh/", TokenRefreshView.as_view()),
    path("auth/me/", auth.MeView.as_view()),
    path("auth/audit-ping/", auth.AuditPingView.as_view()),
]
