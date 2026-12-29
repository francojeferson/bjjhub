"""Cota mensal de consultas e gravação do resultado de uma conferência."""

from django.db.models import F
from django.utils import timezone

from academia.acesso import eh_professor
from academia.models import Situacao

from .fontes import consultar, validar
from .models import Cota

LIMITE_MENSAL = 10  # consultas à IBJJF e à CBJJ por usuário
FATOR_DO_PROFESSOR = 3


def limite_mensal(usuario):
    return LIMITE_MENSAL * (FATOR_DO_PROFESSOR if eh_professor(usuario) else 1)


class LimiteDeConsultas(Exception):
    def __init__(self, limite):
        super().__init__(limite)
        self.limite = limite

    def __str__(self):
        hoje = timezone.localdate()
        volta = hoje.replace(year=hoje.year + hoje.month // 12, month=hoje.month % 12 + 1, day=1)
        return (
            f"Você já usou as {self.limite} consultas deste mês. Elas voltam em {volta:%d/%m/%Y}."
        )


def _mes():
    return timezone.localdate().replace(day=1)


def consultas_restantes(usuario):
    cota = Cota.objects.filter(usuario=usuario, mes=_mes()).first()
    return max(limite_mensal(usuario) - (cota.usadas if cota else 0), 0)


def gastar_consulta(usuario):
    """Conta 1 consulta do mês. A condição vai no UPDATE: 2 cliques não passam do limite."""
    cota, _ = Cota.objects.get_or_create(usuario=usuario, mes=_mes())
    limite = limite_mensal(usuario)
    livre = Cota.objects.filter(pk=cota.pk, usadas__lt=limite)
    if not livre.update(usadas=F("usadas") + 1):
        raise LimiteDeConsultas(limite)


def consultar_com_cota(usuario, tipo, termo):
    validar(tipo, termo)  # um pedido inválido não gasta consulta
    gastar_consulta(usuario)
    return consultar(tipo, termo)


# Sem registro válido, vale a resposta mais informativa entre as fontes.
ORDEM = [Situacao.VARIOS, Situacao.REFINE, Situacao.CANDIDATOS, Situacao.NAO_ENCONTRADO]


def _decidir(resultados):
    """O resultado a gravar, ou None se uma falha impede a conclusão."""
    validos = [r for r in resultados if r.situacao == Situacao.VALIDO]
    if validos:
        return validos[0]
    if any(r.situacao == Situacao.INDISPONIVEL for r in resultados):
        return None  # falha da fonte nunca altera o que já está gravado
    respondidos = [r for r in resultados if r.situacao in ORDEM]
    return min(respondidos, key=lambda r: ORDEM.index(r.situacao), default=None)


def conferir_academia(academia):
    escolhido = _decidir(consultar("equipe", academia.nome))
    if escolhido is None:
        return False
    valido = escolhido.situacao == Situacao.VALIDO
    academia.situacao = escolhido.situacao
    academia.fonte = escolhido.fonte if valido else ""
    academia.registro_externo = escolhido.candidatos[0]["id"] if valido else None
    academia.conferida_em = timezone.now()
    academia.save(update_fields=["situacao", "fonte", "registro_externo", "conferida_em"])
    return True


def conferir_faixa_preta(membro):
    escolhido = _decidir(consultar("faixa_preta", membro.nome))
    if escolhido is None:
        return False
    membro.situacao_faixa_preta = escolhido.situacao
    membro.conferido_em = timezone.now()
    membro.save(update_fields=["situacao_faixa_preta", "conferido_em"])
    return True
