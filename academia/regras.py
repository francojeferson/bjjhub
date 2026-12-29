"""Regras com decisão: funções puras, sem banco e sem rede."""

import math
from dataclasses import dataclass, field

from dateutil.relativedelta import relativedelta

MARGEM_MAXIMA_GPS = 100  # metros: o que o erro do aparelho pode somar ao raio
AVISO_ATRASO_DIAS = 7  # mensalidade: o aluno é avisado
BLOQUEIO_ATRASO_DIAS = 15  # e, depois, não entra. A cláusula vai no contrato.

# Graduação: idade e tempo são da IBJJF (novembro de 2026); as metas de presença, da academia.
ESCALA_INFANTIL = [
    "branca",
    "cinza-branca",
    "cinza",
    "cinza-preta",
    "amarela-branca",
    "amarela",
    "amarela-preta",
    "laranja-branca",
    "laranja",
    "laranja-preta",
    "verde-branca",
    "verde",
    "verde-preta",
]
IDADE_DO_GRUPO = {"cinza": 4, "amarela": 7, "laranja": 10, "verde": 13}
PROXIMA_ADULTA = {"branca": "azul", "azul": "roxa", "roxa": "marrom", "marrom": "preta"}
IDADE_MINIMA = {"azul": 16, "roxa": 16, "marrom": 18, "preta": 19}
MESES_NA_FAIXA = {"azul": 24, "roxa": 18, "marrom": 12}  # só vale a partir dos 18 anos
METAS = {"branca": 35, "azul": 65, "roxa": 75, "marrom": 85}


@dataclass
class Elegibilidade:
    proxima: str | None
    presencas: int
    meta: int | None = None
    motivos: list = field(default_factory=list)

    @property
    def elegivel(self):
        return self.proxima is not None and not self.motivos


def elegibilidade(faixa, nascimento, faixa_desde, presencas, hoje):
    """Se o membro pode ir para a próxima faixa. Exceções de campeões mundiais não entram."""
    idade = hoje.year - nascimento.year  # fórmula da IBJJF
    if idade < 16:
        posicao = ESCALA_INFANTIL.index(faixa) if faixa in ESCALA_INFANTIL else None
        if posicao is None or posicao + 1 >= len(ESCALA_INFANTIL):
            return Elegibilidade(None, presencas)
        proxima = ESCALA_INFANTIL[posicao + 1]
        minima = IDADE_DO_GRUPO[proxima.split("-")[0]]
        motivos = [f"Idade mínima: {minima} anos."] if idade < minima else []
        return Elegibilidade(proxima, presencas, motivos=motivos)

    # A partir dos 16 anos, quem está em faixa infantil vai para a azul.
    proxima = PROXIMA_ADULTA.get(faixa) or ("azul" if faixa in ESCALA_INFANTIL else None)
    if proxima is None:
        return Elegibilidade(None, presencas)
    meta = METAS[faixa if faixa in METAS else "branca"]
    motivos = []
    if idade < IDADE_MINIMA[proxima]:
        motivos.append(f"Idade mínima: {IDADE_MINIMA[proxima]} anos.")
    if idade >= 18 and faixa in MESES_NA_FAIXA:
        liberada_em = faixa_desde + relativedelta(months=MESES_NA_FAIXA[faixa])
        if hoje < liberada_em:
            motivos.append(f"Tempo mínimo na faixa: até {liberada_em:%d/%m/%Y}.")
    if presencas < meta:
        motivos.append(f"Presenças: {presencas} de {meta}.")
    return Elegibilidade(proxima, presencas, meta, motivos)


def numero(texto, limite):
    """Número enviado pelo navegador, ou None. Recusa vazio, nan, inf e fora de ±limite."""
    try:
        valor = float(texto)
    except TypeError, ValueError:
        return None
    return valor if math.isfinite(valor) and abs(valor) <= limite else None


def distancia_m(lat1, lon1, lat2, lon2):
    """Haversine: distância em metros entre dois pontos da Terra."""
    f1, f2 = math.radians(lat1), math.radians(lat2)
    df, dl = f2 - f1, math.radians(lon2 - lon1)
    a = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(a))


def idade_real(nascimento, hoje):
    return (
        hoje.year - nascimento.year - ((hoje.month, hoje.day) < (nascimento.month, nascimento.day))
    )


def dias_de_atraso(plano_valido_ate, hoje):
    """Sem vencimento não há cobrança (bolsa)."""
    return max((hoje - plano_valido_ate).days, 0) if plano_valido_ate else 0


def impedimento(ativo, trancado_desde, plano_valido_ate, hoje):
    """Por que o membro não pode treinar, ou "". Vale no check-in e no lançamento manual."""
    if not ativo:
        return "Matrícula inativa."
    if trancado_desde:
        return f"Matrícula trancada desde {trancado_desde:%d/%m/%Y}."
    if dias_de_atraso(plano_valido_ate, hoje) >= BLOQUEIO_ATRASO_DIAS:
        return f"Mensalidade vencida em {plano_valido_ate:%d/%m/%Y}."
    return ""


def aviso_de_atraso(plano_valido_ate, hoje):
    dias = dias_de_atraso(plano_valido_ate, hoje)
    if not AVISO_ATRASO_DIAS <= dias < BLOQUEIO_ATRASO_DIAS:
        return ""
    faltam = BLOQUEIO_ATRASO_DIAS - dias
    return (
        f"Mensalidade vencida há {dias} dias. Bloqueio em {faltam} dia{'s' if faltam > 1 else ''}."
    )


def situacao_da_mensalidade(trancado_desde, plano_valido_ate, hoje):
    """(rótulo, cor do Bootstrap)."""
    if trancado_desde:
        return "Trancada", "secondary"
    if not plano_valido_ate:
        return "Sem cobrança", "secondary"
    dias = dias_de_atraso(plano_valido_ate, hoje)
    if not dias:
        return "Em dia", "success"
    if dias < BLOQUEIO_ATRASO_DIAS:
        return f"Vencida há {dias} dia{'s' if dias > 1 else ''}", "warning"
    return f"Bloqueada: {dias} dias de atraso", "danger"


def proximo_grau(faixa, idade, graus, presencas):
    """Grau sugerido: os 4 graus dividem a meta da faixa em 5 partes. None se ainda não.

    Regra da academia, não da IBJJF. Vale da branca à marrom, a partir de 16 anos.
    """
    if idade < 16 or faixa not in METAS or graus >= 4:
        return None
    return graus + 1 if presencas * 5 >= METAS[faixa] * (graus + 1) else None


ANTECEDENCIA_DA_TURMA = 30  # minutos antes do início em que o check-in já conta para a turma


def turma_do_horario(turmas, hora):
    """A primeira turma do dia que aceita check-in nesta hora, ou None."""
    agora = hora.hour * 60 + hora.minute
    for turma in turmas:
        inicio = turma.inicio.hour * 60 + turma.inicio.minute - ANTECEDENCIA_DA_TURMA
        if inicio <= agora <= turma.fim.hour * 60 + turma.fim.minute:
            return turma
    return None


def avaliar_checkin(ativo, plano_valido_ate, hoje, distancia, precisao, raio, trancado_desde=None):
    """(liberado, motivo). raio None: a academia não gravou a localização."""
    motivo = impedimento(ativo, trancado_desde, plano_valido_ate, hoje)
    if motivo:
        return False, motivo
    if raio is None:
        return False, "A academia ainda não gravou a localização. Fale com o professor."
    if distancia is None:
        return False, "Permita o acesso à localização e tente de novo."
    margem = min(max(precisao or 0, 0), MARGEM_MAXIMA_GPS)
    if distancia > raio + margem:
        return False, f"Fora da academia: a {distancia:.0f} m."
    return True, ""


def fc_maxima(idade):
    """Fórmula do material de condicionamento."""
    return 205.8 - 0.685 * idade


def sugerir_progressao(sessoes):
    """sessoes: (TTP, TDP, TEP) das moderadas e altas, da mais nova para a mais antiga."""
    ultimas = sessoes[:3]
    return len(ultimas) == 3 and all(
        None not in (ttp, tdp, tep) and ttp >= 8 and tdp <= 3 and tep >= 6
        for ttp, tdp, tep in ultimas
    )
