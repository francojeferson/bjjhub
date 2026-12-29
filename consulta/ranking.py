"""Rankings: prova de participação em campeonatos, nunca de filiação.

As fontes só publicam HTML. Se a estrutura mudar, o resultado é INDISPONÍVEL.
"""

import logging
import urllib.parse
from dataclasses import dataclass, field
from html.parser import HTMLParser
from http.client import HTTPException

from django.conf import settings

from . import fontes

logger = logging.getLogger("bjjhub.consulta")

SITES = {"IBJJF": "https://ibjjf.com", "CBJJ": "https://cbjj.com.br"}
RANKING = {"IBJJF": "ranking-geral-gi", "CBJJ": "ranking-geral-gi-cbjj"}
CATEGORIAS = {"adult": "Adulto", "master": "Master", "juvenile": "Juvenil", "kids": "Kids"}
SEXOS = {"male": "Masculino", "female": "Feminino"}
FAIXAS = {
    "black": "Preta",
    "brown": "Marrom",
    "purple": "Roxa",
    "blue": "Azul",
    "white": "Branca",
    "green": "Verde",
    "orange": "Laranja",
    "yellow": "Amarela",
    "grey": "Cinza",
}
QUADROS = {"home": "Geral", "profile": "Grand Slam"}  # abas do ranking de equipes
SEM_FECHAMENTO = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta"}


@dataclass
class Ranking:
    situacao: str  # "ok", "sem_resultado" ou "indisponivel"
    url_oficial: str
    linhas: list = field(default_factory=list)


class _Campos(HTMLParser):
    """Agrupa em registros o texto dos elementos com certas classes. 'position' abre um."""

    def __init__(self, classes):
        super().__init__()
        self.classes = classes
        self.registros = []
        self._abertos = []  # (tag, classe capturada ou None)
        self._quadro = ""

    def handle_starttag(self, tag, attrs):
        if tag in SEM_FECHAMENTO:
            return
        atributos = dict(attrs)
        nomes = (atributos.get("class") or "").split()
        if "tab-pane" in nomes:
            self._quadro = QUADROS.get(atributos.get("id"), "")
        classe = next((nome for nome in nomes if nome in self.classes), None)
        if classe == "position":
            self.registros.append({"quadro": self._quadro})
        if classe and self.registros:
            self.registros[-1].setdefault(classe, "")
        self._abertos.append((tag, classe))
        self.handle_data(" ")  # o texto de elementos vizinhos não pode grudar

    def handle_endtag(self, tag):
        while self._abertos:
            if self._abertos.pop()[0] == tag:
                break

    def handle_data(self, data):
        classe = next((c for _, c in reversed(self._abertos) if c), None)
        if classe and self.registros and classe in self.registros[-1]:
            self.registros[-1][classe] += data


def _ultimo(texto):
    """'points 2344' vira '2344'."""
    partes = texto.split()
    return partes[-1] if partes else ""


def _buscar(url, classes, exigidas, coluna_pontos, marca_de_vazio):
    try:
        html = fontes._abrir(url, ajax=False).decode("utf-8", errors="replace")
    except (OSError, HTTPException) as erro:
        logger.warning("Ranking falhou: %s", type(erro).__name__)
        return Ranking("indisponivel", url)
    leitor = _Campos(classes)
    leitor.feed(html)
    linhas = [
        {
            "posicao": " ".join(r["position"].split()),
            "nome": " ".join(r["name"].split()),
            "equipe": " ".join(r.get("academy", "").split()),
            "pontos": _ultimo(r[coluna_pontos]),
            "quadro": r["quadro"],
        }
        for r in leitor.registros
        if exigidas <= r.keys()
    ]
    if linhas:
        return Ranking("ok", url, linhas)
    return Ranking("sem_resultado" if marca_de_vazio in html else "indisponivel", url)


def _nome(nome):
    nome = " ".join(nome.split())[:100]
    if len(nome) < 3:
        raise ValueError("Digite 3 caracteres ou mais.")
    return nome


def consultar_atleta(fonte, nome, categoria, sexo, faixa):
    for valor, validos in (
        (fonte, SITES),
        (categoria, CATEGORIAS),
        (sexo, SEXOS),
        (faixa, FAIXAS),
    ):
        if valor not in validos:
            raise ValueError("Escolha um valor da lista.")
    filtros = {
        "s": RANKING[fonte],
        "ranking_category": categoria,
        "gender": sexo,
        "belt": faixa,
        "search": _nome(nome),
    }
    consulta = urllib.parse.urlencode({f"filters[{c}]": v for c, v in filtros.items()})
    url = f"{SITES[fonte]}/{settings.TEMPORADA_RANKING}-athletes-ranking?{consulta}"
    # "academy" só existe na tabela de computador: a de celular repete as linhas sem ela.
    return _buscar(
        url,
        {"position", "name", "academy", "pontuation"},
        {"name", "academy", "pontuation"},
        "pontuation",
        "No results found",
    )


def consultar_equipe(nome):
    consulta = urllib.parse.urlencode({"search[name]": _nome(nome)})
    url = f"{SITES['IBJJF']}/{settings.TEMPORADA_RANKING}-academies-ranking?{consulta}"
    return _buscar(
        url, {"position", "name", "points"}, {"name", "points"}, "points", "academies-list"
    )
