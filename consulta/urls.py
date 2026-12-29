from django.urls import path

from . import views

urlpatterns = [
    path("consulta/", views.consulta, name="consulta"),
    path("consulta/ranking/", views.rankings, name="ranking"),
    path("academia/", views.AcademiaView.as_view(), name="academia"),
    path("academia/conferir/", views.ConferirAcademiaView.as_view(), name="conferir_academia"),
    path("membros/<int:pk>/conferir/", views.ConferirMembroView.as_view(), name="conferir_membro"),
]
