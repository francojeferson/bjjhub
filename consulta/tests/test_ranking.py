from unittest.mock import patch
from urllib.error import URLError

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from academia.tests.base import criar_academia, criar_aluno
from consulta import ranking

# Estrutura das páginas reais, com nomes inventados.
ATLETAS = """
<table class="table"><tr>
<td class='position'>1</td><td class='old-position'><i class="fa fa-minus"></i></td>
<td class='photo reduced'><img src="x.jpg"></td>
<td class='name-academy'><div class='name'><a href="/a">Atleta Fictício</a></div>
<div class='academy'>Equipe Alfa</div></td>
<td class='pontuation'>1100.0</td></tr></table>
<table class="table"><tr>
<td class='position'>1</td><td class='pontuation-name'><div class='pontuation'>1100.0</div>
<div class='name'>Atleta Fictício</div></td></tr></table>
"""
SEM_ATLETAS = "<h4 class='error-message'>No results found, please try again.</h4>"
EQUIPES = """
<ul class='academies-list'><li>
<div class='academy-result' data-toggle='collapse'><div class='position'>
2
</div><div class='name'>
Equipe Alfa
</div><div class='points'><span class='title'>points</span>
<span class='subtitle'>2344</span></div></div>
<div class='collapse'><ul><li><div class='academy-result'><div class='championship'>
<span class='title'>Open</span></div><div class='history-position'><span class='subtitle'>1</span>
</div><div class='history-points'><span class='subtitle'>27</span></div></div></li></ul></div>
</li></ul>
"""


def pagina(html):
    corpo = URLError("sem rede") if html is None else html.encode()
    return patch("consulta.fontes._abrir", side_effect=[corpo])


def atleta(**mudancas):
    dados = {
        "fonte": "IBJJF",
        "nome": "atleta",
        "categoria": "adult",
        "sexo": "male",
        "faixa": "black",
    }
    return ranking.consultar_atleta(**{**dados, **mudancas})


class RankingTest(SimpleTestCase):
    @override_settings(TEMPORADA_RANKING=2027)
    def test_atleta_com_resultado_e_endereco_da_temporada(self):
        with pagina(ATLETAS) as rede:
            resultado = atleta(fonte="CBJJ", nome="Atleta Fictício")
        self.assertEqual(resultado.situacao, "ok")
        self.assertEqual(
            resultado.linhas,
            [
                {
                    "posicao": "1",
                    "nome": "Atleta Fictício",
                    "equipe": "Equipe Alfa",
                    "pontos": "1100.0",
                    "quadro": "",
                }
            ],
        )
        url = rede.call_args.args[0]
        self.assertIn("https://cbjj.com.br/2027-athletes-ranking?", url)
        self.assertIn("filters%5Bs%5D=ranking-geral-gi-cbjj", url)
        self.assertIn("filters%5Bsearch%5D=Atleta+Fict%C3%ADcio", url)

    def test_atleta_sem_resultado(self):
        with pagina(SEM_ATLETAS):
            self.assertEqual(atleta().situacao, "sem_resultado")

    def test_pagina_irreconhecivel_ou_rede_fora_sao_indisponivel(self):
        for html in ("<html><body>manutenção</body></html>", None):
            with self.subTest(html=html), pagina(html):
                self.assertEqual(atleta().situacao, "indisponivel")

    def test_equipe_ignora_o_historico_de_campeonatos(self):
        with pagina(EQUIPES):
            resultado = ranking.consultar_equipe("alfa")
        self.assertEqual(
            resultado.linhas,
            [{"posicao": "2", "nome": "Equipe Alfa", "equipe": "", "pontos": "2344", "quadro": ""}],
        )
        with pagina("<ul class='academies-list'></ul>"):
            self.assertEqual(ranking.consultar_equipe("zzz").situacao, "sem_resultado")

    def test_equipe_separa_o_quadro_geral_do_grand_slam(self):
        abas = "".join(
            f"<div class='tab-pane' id='{aba}'>{EQUIPES}</div>" for aba in ("home", "profile")
        )
        with pagina(abas):
            linhas = ranking.consultar_equipe("alfa").linhas
        self.assertEqual([linha["quadro"] for linha in linhas], ["Geral", "Grand Slam"])

    def test_valores_fora_da_lista_sao_recusados(self):
        for mudanca in ({"fonte": "x"}, {"faixa": "preta"}, {"nome": "ab"}, {"sexo": "?"}):
            with self.subTest(mudanca=mudanca), self.assertRaises(ValueError):
                atleta(**mudanca)


class TelaDeRankingTest(TestCase):
    def setUp(self):
        self.client.force_login(criar_aluno(criar_academia()).usuario)

    def test_tela_mostra_o_resultado_sem_veredito(self):
        with pagina(ATLETAS):
            resposta = self.client.get(
                reverse("ranking"),
                {
                    "o": "atleta",
                    "fonte": "IBJJF",
                    "nome": "atleta",
                    "categoria": "adult",
                    "sexo": "male",
                    "faixa": "black",
                },
            )
        self.assertContains(resposta, "Atleta Fictício")
        self.assertContains(resposta, "não é registro de filiação")
        self.assertNotContains(resposta, "VÁLIDO")

    def test_tela_de_equipe(self):
        with pagina(EQUIPES):
            resposta = self.client.get(reverse("ranking"), {"o": "equipe", "nome": "alfa"})
        self.assertContains(resposta, "2344")
