from django.utils import timezone
from rest_framework import serializers

from academia.acesso import eh_professor, membro_do
from academia.models import Membro, Treino
from academia.servicos import presencas_na_faixa


class MembroSerializer(serializers.ModelSerializer):
    presencas = serializers.SerializerMethodField()

    class Meta:
        model = Membro
        fields = [
            "id",
            "nome",
            "nascimento",
            "faixa",
            "graus",
            "faixa_desde",
            "presencas_anteriores",
            "ativo",
            "plano_valido_ate",
            "presencas",
        ]

    def get_presencas(self, membro) -> int:
        return presencas_na_faixa(membro)

    def validate_nascimento(self, valor):
        if valor > timezone.localdate():
            raise serializers.ValidationError("A data de nascimento está no futuro.")
        return valor


class TreinoSerializer(serializers.ModelSerializer):
    membro = serializers.PrimaryKeyRelatedField(queryset=Membro.objects.none(), required=False)

    class Meta:
        model = Treino
        fields = ["id", "membro", "data", "tipo", "intensidade", "tep", "ttp", "tdp", "notas"]

    def get_fields(self):
        campos = super().get_fields()
        usuario = getattr(self.context.get("request"), "user", None)
        membro = membro_do(usuario) if usuario else None
        if membro:
            # Só ids permitidos são aceitos: o professor, a academia; o aluno, ele mesmo.
            campos["membro"].queryset = (
                membro.academia.membros.all()
                if eh_professor(usuario)
                else Membro.objects.filter(pk=membro.pk)
            )
        return campos
