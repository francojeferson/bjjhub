"""Regras com decisão: funções puras, sem banco e sem rede."""

import math

MARGEM_MAXIMA_GPS = 100  # metros: o que o erro do aparelho pode somar ao raio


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


def avaliar_checkin(ativo, plano_valido_ate, hoje, distancia, precisao, raio):
    """(liberado, motivo). raio None: a academia não gravou a localização."""
    if not ativo:
        return False, "Matrícula inativa."
    if plano_valido_ate and plano_valido_ate < hoje:
        return False, f"Plano vencido em {plano_valido_ate:%d/%m/%Y}."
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
