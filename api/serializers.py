from rest_framework import serializers

from academia.acesso import eh_professor, membro_do
from academia.models import Membro, Treino
from academia.servicos import presencas_na_faixa
from ia import evasao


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
            "matriculado_em",
            "ativo",
            "plano_valido_ate",
            "trancado_desde",
            "responsavel_nome",
            "responsavel_contato",
            "presencas",
        ]
        read_only_fields = ["trancado_desde"]

    def validate(self, dados):
        """A regra do responsável mora no modelo: aqui só se junta o novo com o gravado."""
        campos = ("nascimento", "responsavel_nome", "responsavel_contato")
        juntos = {c: dados.get(c, getattr(self.instance, c, "")) for c in campos}
        Membro(**juntos).clean()
        return dados

    def get_presencas(self, membro) -> int:
        return presencas_na_faixa(membro)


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


class EvasaoEntrada(serializers.Serializer):
    def get_fields(self):
        return {
            campo: serializers.IntegerField(min_value=minimo, max_value=maximo)
            for campo, (minimo, maximo) in evasao.LIMITES.items()
        }


class EvasaoSaida(serializers.Serializer):
    classe = serializers.ChoiceField(["risco", "sem_risco"])
    probabilidade = serializers.FloatField(help_text="Probabilidade de evasão, de 0 a 1.")
    dados_ficticios = serializers.BooleanField(help_text="O modelo aprendeu com dados fictícios.")


class TextoTreinoEntrada(serializers.Serializer):
    texto = serializers.CharField(max_length=500, help_text="Como foi o treino.")


class TreinoSugerido(serializers.Serializer):
    tipo = serializers.ChoiceField(Treino.Tipo.choices)
    intensidade = serializers.ChoiceField(Treino.Intensidade.choices, allow_blank=True)
    tep = serializers.IntegerField(allow_null=True)
    ttp = serializers.IntegerField(allow_null=True)
    tdp = serializers.IntegerField(allow_null=True)


class ResumoEntrada(serializers.Serializer):
    membro = serializers.IntegerField(min_value=1, help_text="Id de um membro da sua academia.")


class ConsultaEntrada(serializers.Serializer):
    tipo = serializers.ChoiceField(["faixa_preta", "equipe"])
    termo = serializers.CharField(min_length=3, max_length=100)


class ConsultaSaida(serializers.Serializer):
    fonte = serializers.CharField()
    situacao = serializers.CharField()
    rotulo = serializers.CharField()
    candidatos = serializers.ListField(child=serializers.DictField())
    url_oficial = serializers.CharField(allow_null=True)


class ResumoSaida(serializers.Serializer):
    resumo = serializers.CharField()
    base = serializers.DictField(help_text="Os números usados no resumo.")
    periodo_dias = serializers.IntegerField()
