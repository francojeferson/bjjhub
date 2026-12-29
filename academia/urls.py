from django.urls import path

from . import views

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("membros/", views.MembroListView.as_view(), name="membro_lista"),
    path("membros/novo/", views.MembroCreateView.as_view(), name="membro_criar"),
    path("membros/<int:pk>/", views.MembroUpdateView.as_view(), name="membro_editar"),
    path("membros/<int:pk>/excluir/", views.MembroDeleteView.as_view(), name="membro_excluir"),
]
