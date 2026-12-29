"""Liga os modelos de IA aos dados da academia. Usado pelas telas e pela API."""

from datetime import timedelta
from types import SimpleNamespace

from django.utils import timezone
from rest_framework.throttling import ScopedRateThrottle

from academia.models import Faixa
from academia.servicos import dias_com_entrada, taxas

from . import evasao, llm

LIMITE_DA_IA = "Muitos pedidos à IA. Aguarde um minuto."


def dentro_do_limite(request):
    """Os botões de IA das telas dividem com a API o limite por minuto de cada usuário."""
    return ScopedRateThrottle().allow_request(request, SimpleNamespace(throttle_scope="ia"))


def _limitar(valor, campo):
    minimo, maximo = evasao.LIMITES[campo]
    return max(minimo, min(valor, maximo))


def medidas_do_membro(membro, hoje):
    ultima = membro.entradas.filter(liberada=True).first()  # ordenada da mais nova para a antiga
    referencia = timezone.localdate(ultima.momento) if ultima else membro.matriculado_em
    inicio = membro.matriculado_em
    meses = (hoje.year - inicio.year) * 12 + hoje.month - inicio.month - (hoje.day < inicio.day)
    return {
        "freq_30d": dias_com_entrada(membro, hoje - timedelta(days=29)),
        "dias_sem_treinar": _limitar((hoje - referencia).days, "dias_sem_treinar"),
        "meses_academia": _limitar(meses, "meses_academia"),
        "idade": _limitar(hoje.year - membro.nascimento.year, "idade"),
        "faixa_ordem": Faixa.values.index(membro.faixa),
    }


def risco_dos_membros(academia, hoje):
    """Membros ativos com a classe e a probabilidade de evasão, do maior risco para o menor."""
    pacote = evasao.carregar()
    linhas = []
    for membro in academia.membros.filter(ativo=True):
        classe, probabilidade = evasao.prever(medidas_do_membro(membro, hoje), pacote)
        linhas.append(
            {"membro": membro, "classe": classe, "percentual": round(probabilidade * 100)}
        )
    return sorted(linhas, key=lambda linha: -linha["percentual"])


def resumo_do_membro(membro, hoje):
    desde = hoje - timedelta(days=29)
    treinos = list(membro.treinos.filter(data__gte=desde))
    valores = [taxas(treino) for treino in treinos]

    def media(posicao):
        presentes = [v[posicao] for v in valores if v[posicao] is not None]
        return round(sum(presentes) / len(presentes), 1) if presentes else None

    base = {
        "presencas": dias_com_entrada(membro, desde),
        "treinos": len(treinos),
        "tep_medio": media(0),
        "ttp_medio": media(1),
        "tdp_medio": media(2),
        "dias_sem_treinar": medidas_do_membro(membro, hoje)["dias_sem_treinar"],
    }
    if treinos or base["presencas"]:
        resumo = llm.resumir(base, [t.notas for t in treinos if t.notas][:20])
    else:
        resumo = "Sem presenças nem treinos nos últimos 30 dias."
    return {"resumo": resumo, "base": base, "periodo_dias": 30}
