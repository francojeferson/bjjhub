"""Operações com banco usadas pelas telas e pela API."""

from django.db.models import Avg
from django.db.models.functions import TruncDate

from .models import Treino


def ler_texto(arquivo):
    """Texto de um arquivo enviado: UTF-8, com ou sem BOM, ou o cp1252 do Excel em português."""
    conteudo = arquivo.read()
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252")


def dias_com_entrada(membro, desde):
    """Quantos dias distintos têm entrada liberada a partir de uma data."""
    return (
        membro.entradas.filter(liberada=True, momento__date__gte=desde)
        .order_by()  # a ordenação padrão quebraria o distinct
        .annotate(dia=TruncDate("momento"))
        .values("dia")
        .distinct()
        .count()
    )


def presencas_na_faixa(membro):
    """Saldo anterior mais os dias presentes desde a faixa atual."""
    return membro.presencas_anteriores + dias_com_entrada(membro, membro.faixa_desde)


def taxas(treino):
    """(TEP, TTP, TDP). No condicionamento, a média dos exercícios registrados."""
    if treino.tipo == Treino.Tipo.CONDICIONAMENTO:
        medias = treino.exercicios.aggregate(tep=Avg("tep"), ttp=Avg("ttp"), tdp=Avg("tdp"))
        if medias["tep"] is not None:
            return tuple(round(medias[c], 1) for c in ("tep", "ttp", "tdp"))
    return (treino.tep, treino.ttp, treino.tdp)
