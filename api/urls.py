from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from . import views

router = DefaultRouter()
router.register("membros", views.MembroViewSet, basename="api-membro")
router.register("treinos", views.TreinoViewSet, basename="api-treino")

urlpatterns = [
    path("auth/token/", TokenObtainPairView.as_view(), name="token"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("consulta/", views.ConsultaView.as_view(), name="api-consulta"),
    path("ia/evasao/", views.EvasaoView.as_view(), name="api-evasao"),
    path("ia/treino-por-texto/", views.TreinoPorTextoView.as_view(), name="api-treino-texto"),
    path("ia/resumo/", views.ResumoView.as_view(), name="api-resumo"),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger"),
    path("", include(router.urls)),
]
