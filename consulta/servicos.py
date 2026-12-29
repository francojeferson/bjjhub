"""Grava no cadastro o resultado de uma conferência."""

from django.utils import timezone

from academia.models import Situacao

from .fontes import consultar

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
