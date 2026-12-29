from django.urls import path

from . import views

urlpatterns = [
    path("", views.InicioView.as_view(), name="ia_inicio"),
    path("exemplo.csv", views.ExemploCsvView.as_view(), name="ia_exemplo_csv"),
    path("importar/", views.ImportarView.as_view(), name="ia_importar"),
    path("amostras/", views.AmostrasView.as_view(), name="ia_amostras"),
    path("treinar/", views.TreinarView.as_view(), name="ia_treinar"),
    path("matriz/", views.MatrizView.as_view(), name="ia_matriz"),
    path("roc/", views.RocView.as_view(), name="ia_roc"),
    path("precision-recall/", views.PrView.as_view(), name="ia_pr"),
    path("inferencia/", views.InferenciaView.as_view(), name="ia_inferencia"),
    path("risco/", views.RiscoView.as_view(), name="ia_risco"),
    path("resumo/<int:pk>/", views.ResumoView.as_view(), name="ia_resumo"),
]
