import django_tables2 as tables
from django_tables2.utils import A

from .models import Membro


class MembroTable(tables.Table):
    nome = tables.LinkColumn("membro_editar", args=[A("pk")])
    diario = tables.LinkColumn(
        "diario_membro", args=[A("pk")], text="Diário", orderable=False, verbose_name=""
    )
    excluir = tables.LinkColumn(
        "membro_excluir", args=[A("pk")], text="Excluir", orderable=False, verbose_name=""
    )

    class Meta:
        model = Membro
        fields = ["nome", "faixa", "graus", "ativo", "plano_valido_ate"]
        attrs = {"class": "table table-striped table-hover align-middle"}
        empty_text = "Nenhum membro encontrado."
