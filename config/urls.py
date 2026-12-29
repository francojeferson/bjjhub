from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path, reverse_lazy

urlpatterns = [
    path("admin/", admin.site.urls),
    path("entrar/", auth_views.LoginView.as_view(), name="login"),
    path("sair/", auth_views.LogoutView.as_view(), name="logout"),
    path(
        "senha/",
        auth_views.PasswordChangeView.as_view(success_url=reverse_lazy("senha_ok")),
        name="senha",
    ),
    path("senha/ok/", auth_views.PasswordChangeDoneView.as_view(), name="senha_ok"),
    path("api/v1/", include("api.urls")),
    path("ia/", include("ia.urls")),
    path("", include("consulta.urls")),
    path("", include("academia.urls")),
]
