import json
from datetime import date
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from academia.tests.base import criar_academia, criar_aluno, criar_professor
from consulta import servicos

VAZIO = json.dumps({"data": [], "meta": {"recordCount": 0}}).encode()
CONSULTA = {"tipo": "faixa_preta", "termo": "rui exemplar"}


class CotaDeConsultasTest(TestCase):
    def setUp(self):
        cache.clear()
        self.academia = criar_academia("Alliance Jiu Jitsu")
        self.professor = criar_professor(self.academia)
        self.aluno = criar_aluno(self.academia)
        self.client.force_login(self.aluno.usuario)
        rede = patch("consulta.fontes._abrir", return_value=VAZIO)
        self.rede = rede.start()
        self.addCleanup(rede.stop)

    def consultar(self, **mudancas):
        return self.client.get(reverse("consulta"), {**CONSULTA, **mudancas})

    def test_dez_por_mes_e_a_decima_primeira_nao_chega_a_fonte(self):
        for restam in range(9, -1, -1):
            self.assertContains(self.consultar(), f"Restam {restam} de 10")
        chamadas = self.rede.call_count
        self.assertContains(self.consultar(), "Você já usou as 10 consultas deste mês")
        self.assertEqual(self.rede.call_count, chamadas)

    def test_cada_usuario_tem_a_sua_cota_e_o_mes_novo_zera(self):
        for _ in range(10):
            self.consultar()
        self.client.force_login(self.professor.usuario)
        self.assertContains(self.consultar(), "Restam 29 de 30")  # o professor tem o triplo
        with patch("consulta.servicos.timezone.localdate", return_value=date(2099, 2, 3)):
            self.assertEqual(servicos.consultas_restantes(self.aluno.usuario), 10)

    def test_pedido_invalido_nao_gasta(self):
        for termo in ("", "ab", "!!!"):
            self.consultar(termo=termo)
        self.assertEqual(servicos.consultas_restantes(self.aluno.usuario), 10)

    def test_api_ranking_e_conferencia_usam_a_mesma_cota(self):
        api = APIClient()
        api.force_authenticate(self.professor.usuario)
        self.client.force_login(self.professor.usuario)
        for _ in range(10):
            self.assertEqual(api.get("/api/v1/consulta/", CONSULTA).status_code, 200)
        for _ in range(10):
            self.client.get(reverse("ranking"), {"o": "equipe", "nome": "alfa"})
        for _ in range(10):
            self.client.post(reverse("conferir_academia"))
        chamadas = self.rede.call_count
        resposta = api.get("/api/v1/consulta/", CONSULTA)
        self.assertEqual(resposta.status_code, 429)
        self.assertIn("30 consultas", resposta.data["detail"])
        ranking = self.client.get(reverse("ranking"), {"o": "equipe", "nome": "alfa"})
        self.assertContains(ranking, "Você já usou")
        conferencia = self.client.post(reverse("conferir_academia"), follow=True)
        self.assertContains(conferencia, "Você já usou")
        self.assertEqual(self.rede.call_count, chamadas)


class LimiteDaIaNasTelasTest(TestCase):
    def test_botao_de_ia_para_no_decimo_primeiro_pedido_do_minuto(self):
        cache.clear()
        aluno = criar_aluno(criar_academia())
        self.client.force_login(aluno.usuario)
        dados = {"acao": "preencher", "relato": "aula leve"}
        sugestao = {"tipo": "aula", "intensidade": "", "tep": 2, "ttp": None, "tdp": 1}
        with patch("academia.views.extrair_treino", return_value=sugestao) as ia:
            for _ in range(11):
                resposta = self.client.post(reverse("treino_novo"), dados)
        self.assertEqual(ia.call_count, 10)
        self.assertContains(resposta, "Aguarde um minuto")
