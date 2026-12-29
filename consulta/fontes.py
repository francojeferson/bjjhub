"""Consulta ao vivo à IBJJF e à CBJJ: uma requisição por pergunta, só a primeira página.

As duas fontes não documentam estes endereços e podem mudá-los. Qualquer resposta fora do
esperado vira INDISPONÍVEL, e nunca "não encontrado".
"""

import json
import logging
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from http.client import HTTPException

from academia.models import Situacao

logger = logging.getLogger("bjjhub.consulta")

# (fonte, endereço, parâmetro de busca, página oficial). Endereço None: a fonte não publica.
FONTES = {
    "faixa_preta": [
        (
            "IBJJF",
            "https://ibjjf.com/api/v1/athletes/black_belts_list.json",
            "name",
            "https://ibjjf.com/certified-black-belts",
        ),
        ("CBJJ", None, None, None),
    ],
    "equipe": [
        (
            "IBJJF",
            "https://ibjjf.com/api/v1/academies/list.json",
            "keyword",
            "https://ibjjf.com/registered-academies",
        ),
        (
            "CBJJ",
            "https://cbjj.com.br/api/v1/academies/list.json",
            "keyword",
            "https://cbjj.com.br/registered-academies",
        ),
    ],
}


@dataclass
class Resultado:
    fonte: str
    situacao: str
    candidatos: list = field(default_factory=list)
    url_oficial: str | None = None

    @property
    def rotulo(self):
        return Situacao(self.situacao).label


class _SemRedirecionamento(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # um redirecionamento (para /404) é fonte quebrada


def _abrir(url, ajax=True):
    cabecalhos = {"User-Agent": "bjjhub/1.0"}
    if ajax:
        cabecalhos.update({"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})
    pedido = urllib.request.Request(url, headers=cabecalhos)
    abridor = urllib.request.build_opener(_SemRedirecionamento)
    with abridor.open(pedido, timeout=10) as resposta:
        return resposta.read(2_000_000)


def palavras(texto):
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return "".join(c if c.isalnum() else " " for c in sem_acento.lower()).split()


def _faixa_preta(valor):
    """'black-4' vira 'Preta 4º grau'. Outros valores aparecem como a fonte escreve."""
    cor, _, grau = str(valor).rpartition("-")
    if cor == "black":
        return f"Preta {grau}º grau" if grau.isdigit() and grau != "0" else "Preta"
    return "Preta" if valor == "black" else str(valor)


def _ler(tipo, corpo):
    """(registros, total na fonte). Levanta erro se o formato mudou."""
    dados = json.loads(corpo)
    if tipo == "faixa_preta":
        itens = dados["data"]
        total = int(dados["meta"]["recordCount"])
        registros = [
            {
                "nome": str(item["attributes"]["name"]),
                "faixa": _faixa_preta(item["attributes"]["belt"]),
                "equipe": item["attributes"].get("academy") or "",
                "id": item.get("id"),
            }
            for item in itens
        ]
    else:
        itens = dados["list"]
        total = int(dados["pagination"]["totalRecords"])
        registros = [
            {
                "nome": str(item["name"]),
                "cidade": item.get("city") or "",
                "responsavel": item.get("responsible") or "",
                "federacao": item.get("federationAbbr") or "",
                "id": item.get("id"),
            }
            for item in itens
        ]
    return registros, total


def _avaliar(termo, registros, total):
    procuradas = set(palavras(termo))
    iguais = [r for r in registros if procuradas <= set(palavras(r["nome"]))]
    if iguais:
        if len(palavras(termo)) < 2:
            return Situacao.CANDIDATOS, iguais
        return (Situacao.VALIDO if len(iguais) == 1 else Situacao.VARIOS), iguais
    if total > len(registros):
        return Situacao.REFINE, []
    return Situacao.NAO_ENCONTRADO, []


def _consultar_fonte(tipo, termo, fonte, endereco, parametro, oficial):
    if endereco is None:
        return Resultado(fonte, Situacao.SEM_CONSULTA)
    url = f"{endereco}?{urllib.parse.urlencode({'page': 1, parametro: termo})}"
    try:
        registros, total = _ler(tipo, _abrir(url))
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError) as erro:
        logger.warning("Consulta à %s falhou: %s", fonte, type(erro).__name__)
        return Resultado(fonte, Situacao.INDISPONIVEL, url_oficial=oficial)
    situacao, candidatos = _avaliar(termo, registros, total)
    return Resultado(fonte, situacao, candidatos, oficial)


def validar(tipo, termo):
    """O termo pronto para a fonte. ValueError se o pedido for inválido."""
    if tipo not in FONTES:
        raise ValueError("Escolha faixa-preta ou equipe.")
    termo = " ".join(termo.split())[:100]
    if len(termo) < 3 or not palavras(termo):
        raise ValueError("Digite 3 caracteres ou mais.")
    return termo


def consultar(tipo, termo):
    """Uma lista com o resultado de cada fonte. ValueError se o pedido for inválido."""
    termo = validar(tipo, termo)
    return [_consultar_fonte(tipo, termo, *fonte) for fonte in FONTES[tipo]]
