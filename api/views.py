from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_filters import rest_framework as filtros
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, viewsets
from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from academia.acesso import eh_professor, membro_do
from academia.models import Membro, Treino
from consulta.servicos import LimiteDeConsultas, consultar_com_cota
from ia import evasao, llm, servicos

from .permissoes import EhProfessor, TemMembro
from .serializers import (
    ConsultaEntrada,
    ConsultaSaida,
    EvasaoEntrada,
    EvasaoSaida,
    MembroSerializer,
    ResumoEntrada,
    ResumoSaida,
    TextoTreinoEntrada,
    TreinoSerializer,
    TreinoSugerido,
)


@extend_schema_view(
    list=extend_schema(summary="Listar os membros da academia", tags=["Membros"]),
    retrieve=extend_schema(summary="Consultar um membro", tags=["Membros"]),
    create=extend_schema(summary="Cadastrar um membro", tags=["Membros"]),
    partial_update=extend_schema(summary="Alterar um membro", tags=["Membros"]),
    destroy=extend_schema(summary="Excluir um membro", tags=["Membros"]),
)
class MembroViewSet(viewsets.ModelViewSet):
    serializer_class = MembroSerializer
    permission_classes = [IsAuthenticated, EhProfessor]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_fields = ["faixa", "ativo"]
    search_fields = ["nome"]
    ordering_fields = ["nome", "nascimento"]
    ordering = ["nome"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Membro.objects.none()
        membro = membro_do(self.request.user)
        membros = Membro.objects.filter(academia=membro.academia)
        if self.action == "destroy":
            membros = membros.exclude(pk=membro.pk)
        return membros

    def perform_create(self, serializer):
        serializer.save(academia=membro_do(self.request.user).academia)


class TreinoFiltro(filtros.FilterSet):
    # Um número, e não uma escolha entre membros: a escolha revelaria quem existe.
    membro = filtros.NumberFilter(field_name="membro_id")

    class Meta:
        model = Treino
        fields = ["tipo", "data"]


@extend_schema_view(
    list=extend_schema(summary="Listar treinos", tags=["Diário"]),
    retrieve=extend_schema(summary="Consultar um treino", tags=["Diário"]),
    create=extend_schema(summary="Registrar um treino", tags=["Diário"]),
)
class TreinoViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = TreinoSerializer
    permission_classes = [IsAuthenticated, TemMembro]
    filterset_class = TreinoFiltro
    ordering_fields = ["data"]
    ordering = ["-data", "-id"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Treino.objects.none()
        membro = membro_do(self.request.user)
        if eh_professor(self.request.user):
            return Treino.objects.filter(membro__academia=membro.academia)
        return Treino.objects.filter(membro=membro)

    def perform_create(self, serializer):
        dados = serializer.validated_data
        serializer.save(
            membro=dados.get("membro") or membro_do(self.request.user), autor=self.request.user
        )


def _validar(serializer_class, request):
    serializer = serializer_class(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class ConsultaView(APIView):
    throttle_scope = "consulta"  # 20 por minuto, além da cota de 10 por mês

    @extend_schema(
        summary="Consultar faixa-preta ou equipe na IBJJF e na CBJJ",
        tags=["Consulta"],
        parameters=[ConsultaEntrada],
        responses=ConsultaSaida(many=True),
    )
    def get(self, request):
        entrada = ConsultaEntrada(data=request.query_params)
        entrada.is_valid(raise_exception=True)
        try:
            resultados = consultar_com_cota(request.user, **entrada.validated_data)
        except ValueError as erro:
            raise ValidationError({"termo": [str(erro)]}) from None
        except LimiteDeConsultas as erro:
            raise Throttled(detail=str(erro)) from None
        return Response(ConsultaSaida(resultados, many=True).data)


class ServicoDeIa(APIView):
    throttle_scope = "ia"  # 10 por minuto: protege a cota do serviço externo


class EvasaoView(ServicoDeIa):
    permission_classes = [IsAuthenticated, EhProfessor]

    @extend_schema(
        summary="IA 1: classificar o risco de evasão (KNN)",
        tags=["IA"],
        request=EvasaoEntrada,
        responses=EvasaoSaida,
    )
    def post(self, request):
        classe, probabilidade = evasao.prever(_validar(EvasaoEntrada, request))
        return Response(
            {"classe": classe, "probabilidade": round(probabilidade, 3), "dados_ficticios": True}
        )


class TreinoPorTextoView(ServicoDeIa):
    permission_classes = [IsAuthenticated, TemMembro]

    @extend_schema(
        summary="IA 2: transformar um relato em registro de treino (Groq)",
        description="Não grava nada. O texto é enviado a uma empresa externa.",
        tags=["IA"],
        request=TextoTreinoEntrada,
        responses=TreinoSugerido,
    )
    def post(self, request):
        return Response(llm.extrair_treino(_validar(TextoTreinoEntrada, request)["texto"]))


class ResumoView(ServicoDeIa):
    permission_classes = [IsAuthenticated, EhProfessor]

    @extend_schema(
        summary="IA 3: resumir os últimos 30 dias de um aluno (Groq)",
        description="Envia números e notas, sem o nome, a uma empresa externa.",
        tags=["IA"],
        request=ResumoEntrada,
        responses=ResumoSaida,
    )
    def post(self, request):
        membro = get_object_or_404(
            Membro,
            pk=_validar(ResumoEntrada, request)["membro"],
            academia=membro_do(request.user).academia,
        )
        return Response(servicos.resumo_do_membro(membro, timezone.localdate()))
