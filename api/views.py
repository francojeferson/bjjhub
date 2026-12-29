from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, viewsets
from rest_framework.permissions import IsAuthenticated

from academia.acesso import eh_professor, membro_do
from academia.models import Membro, Treino

from .permissoes import EhProfessor, TemMembro
from .serializers import MembroSerializer, TreinoSerializer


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
    filterset_fields = ["membro", "tipo", "data"]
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
