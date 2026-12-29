from django.urls import path

from . import views

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("membros/", views.MembroListView.as_view(), name="membro_lista"),
    path("membros/importar/", views.ImportarMembrosView.as_view(), name="membro_importar"),
    path("checkin/", views.CheckinView.as_view(), name="checkin"),
    path("checkin/<int:pk>/", views.CheckinResultadoView.as_view(), name="checkin_resultado"),
    path("diario/", views.DiarioView.as_view(), name="diario"),
    path("diario/novo/", views.NovoTreinoView.as_view(), name="treino_novo"),
    path("diario/<int:pk>/", views.DiarioView.as_view(), name="diario_membro"),
    path("diario/<int:pk>/novo/", views.NovoTreinoView.as_view(), name="treino_novo_membro"),
    path("treinos/<int:pk>/", views.TreinoView.as_view(), name="treino"),
    path("treinos/<int:pk>/fc/", views.ImportarFcView.as_view(), name="treino_fc"),
    path("graduacao/", views.GraduacaoView.as_view(), name="graduacao"),
    path("videos/", views.lista_de_videos, name="videos"),
    path("videos/<int:pk>/arquivo/", views.arquivo_de_video, name="video_arquivo"),
    path("entradas/", views.EntradasView.as_view(), name="entradas"),
    path("entradas/lancar/", views.LancarEntradaView.as_view(), name="entrada_lancar"),
    path("entradas/presencas.csv", views.PresencasCsvView.as_view(), name="presencas_csv"),
    path("entradas/<int:pk>/foto/", views.FotoView.as_view(), name="entrada_foto"),
    path("academia/local/", views.LocalView.as_view(), name="academia_local"),
    path("mensalidade/", views.MensalidadeView.as_view(), name="mensalidade"),
    path("turmas/", views.TurmasView.as_view(), name="turmas"),
    path("turmas/<int:pk>/excluir/", views.ExcluirTurmaView.as_view(), name="turma_excluir"),
    path("cobranca/", views.CobrancaView.as_view(), name="cobranca"),
    path("membros/<int:pk>/pagamento/", views.PagamentoView.as_view(), name="pagamento_novo"),
    path("membros/<int:pk>/trancamento/", views.TrancamentoView.as_view(), name="trancamento"),
    path("membros/novo/", views.MembroCreateView.as_view(), name="membro_criar"),
    path("membros/<int:pk>/", views.MembroUpdateView.as_view(), name="membro_editar"),
    path("membros/<int:pk>/excluir/", views.MembroDeleteView.as_view(), name="membro_excluir"),
]
