"""Operações com banco usadas pelas telas e pela API."""

from django.db.models.functions import TruncDate


def presencas_na_faixa(membro):
    """Saldo anterior mais os dias distintos com entrada liberada desde a faixa atual."""
    dias = (
        membro.entradas.filter(liberada=True, momento__date__gte=membro.faixa_desde)
        .order_by()  # a ordenação padrão quebraria o distinct
        .annotate(dia=TruncDate("momento"))
        .values("dia")
        .distinct()
        .count()
    )
    return membro.presencas_anteriores + dias
