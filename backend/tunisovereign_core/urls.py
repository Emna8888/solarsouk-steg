"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from . import api_rest, auth

router = DefaultRouter()
router.register("microgrids", api_rest.MicroGridViewSet)
router.register("nodes", api_rest.EnergyNodeViewSet)
router.register("telemetry", api_rest.TelemetryReadingViewSet)
router.register("anomalies", api_rest.AnomalyViewSet)
router.register("pump-schedules", api_rest.PumpScheduleViewSet)
router.register("settlements", api_rest.NetMeterSettlementViewSet)
router.register("agent-executions", api_rest.AgentExecutionViewSet)
router.register("zk-receipts", api_rest.ZKReceiptViewSet)

urlpatterns = [
    path("auth/register/", auth.RegisterView.as_view()),
    path("auth/login/", auth.LoginView.as_view()),
    path("auth/refresh/", TokenRefreshView.as_view()),
    path("auth/me/", auth.MeView.as_view()),
    path("auth/audit-ping/", auth.AuditPingView.as_view()),
    path("v1/darja-intent/", api_rest.DarjaIntentView.as_view()),
    path("v1/external-irradiance/", api_rest.ExternalIrradianceView.as_view()),
    path("v1/", include(router.urls)),
]
