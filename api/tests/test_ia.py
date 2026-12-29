import json
from unittest.mock import patch

import httpx
from django.test import override_settings
from groq import APITimeoutError
from rest_framework.test import APITestCase

from academia.models import Treino
from academia.tests.base import criar_academia, criar_aluno, criar_membro, criar_professor
from ia import evasao
from ia.models import Amostra
from ia.tests.base import ModeloTemporario

EVASAO = "/api/v1/ia/evasao/"
TEXTO = "/api/v1/ia/treino-por-texto/"
RESUMO = "/api/v1/ia/resumo/"
MEDIDAS = {
    "freq_30d": 0,
    "dias_sem_treinar": 60,
    "meses_academia": 3,
    "idade": 20,
    "faixa_ordem": 0,
}


class ApiDeIaTest(ModeloTemporario, APITestCase):
    def setUp(self):
        super().setUp()
        self.alfa = criar_academia("Academia Alfa")
        self.professor = criar_professor(self.alfa)
        self.aluno = criar_aluno(self.alfa, nome="Joana Sobrenome")
        self.fora = criar_membro(criar_academia("Academia Beta"), "Caio de Outra")
        self.client.force_authenticate(self.professor.usuario)

    def treinar(self):
        Amostra.objects.bulk_create([Amostra(**d) for d in evasao.gerar_dados(300)])
        evasao.treinar()

    def test_evasao_valida_classifica(self):
        self.treinar()
        resposta = self.client.post(EVASAO, MEDIDAS)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.data["classe"], "risco")
        self.assertTrue(resposta.data["dados_ficticios"])
        self.assertTrue(0.5 <= resposta.data["probabilidade"] <= 1)

    def test_evasao_com_campo_fora_do_limite_ou_ausente_400(self):
        resposta = self.client.post(EVASAO, {**MEDIDAS, "freq_30d": 99, "idade": "abc"})
        self.assertEqual(resposta.status_code, 400)
        self.assertEqual(set(resposta.data), {"freq_30d", "idade"})
        self.assertEqual(self.client.post(EVASAO, {}).status_code, 400)

    def test_evasao_sem_modelo_503(self):
        resposta = self.client.post(EVASAO, MEDIDAS)
        self.assertEqual(resposta.status_code, 503)
        self.assertIn("treine o modelo", resposta.data["detail"])

    def test_evasao_e_resumo_sao_do_professor(self):
        self.client.force_authenticate(self.aluno.usuario)
        self.assertEqual(self.client.post(EVASAO, MEDIDAS).status_code, 403)
        self.assertEqual(self.client.post(RESUMO, {"membro": self.aluno.pk}).status_code, 403)

    def test_texto_sem_chave_503(self):
        resposta = self.client.post(TEXTO, {"texto": "treino leve"})
        self.assertEqual(resposta.status_code, 503)

    @override_settings(GROQ_API_KEY="chave-de-teste")
    def test_texto_com_groq_lenta_504(self):
        with patch("ia.llm.Groq") as groq:
            cliente = groq.return_value.__enter__.return_value
            cliente.chat.completions.create.side_effect = APITimeoutError(
                request=httpx.Request("POST", "http://groq.invalid")
            )
            resposta = self.client.post(TEXTO, {"texto": "treino leve"})
        self.assertEqual(resposta.status_code, 504)

    def test_texto_extrai_os_campos_e_nao_grava(self):
        extraido = {"tipo": "condicionamento", "intensidade": "alta", "tep": 8, "ttp": 8, "tdp": 3}
        with patch("ia.llm.completar", return_value=json.dumps(extraido)):
            resposta = self.client.post(TEXTO, {"texto": "condicionamento pesado"})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.data, extraido)
        self.assertEqual(Treino.objects.count(), 0)

    def test_resposta_fora_do_formato_502_e_nada_gravado(self):
        for ruim in (
            "isto não é json",
            "[1, 2]",
            json.dumps({"tipo": "aula", "tep": 15}),
            json.dumps({"tipo": "luta"}),
            json.dumps({"tep": 5}),
        ):
            with self.subTest(ruim), patch("ia.llm.completar", return_value=ruim):
                resposta = self.client.post(TEXTO, {"texto": "treino"})
                self.assertEqual(resposta.status_code, 502)
        self.assertEqual(Treino.objects.count(), 0)

    def test_texto_vazio_ou_longo_400(self):
        for texto in ("", "   ", "a" * 501):
            with self.subTest(len(texto)):
                self.assertEqual(self.client.post(TEXTO, {"texto": texto}).status_code, 400)

    def test_resumo_envia_numeros_e_notas_sem_o_nome(self):
        Treino.objects.create(membro=self.aluno, tep=6, ttp=8, tdp=2, notas="guarda boa")
        with patch("ia.llm.completar", return_value="Resumo de teste.") as completar:
            resposta = self.client.post(RESUMO, {"membro": self.aluno.pk})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.data["resumo"], "Resumo de teste.")
        self.assertEqual(resposta.data["base"]["treinos"], 1)
        self.assertEqual(resposta.data["base"]["ttp_medio"], 8)
        enviado = " ".join(str(a) for a in completar.call_args.args)
        self.assertIn("guarda boa", enviado)
        self.assertNotIn("Joana", enviado)

    def test_resumo_sem_dados_nao_chama_a_ia(self):
        with patch("ia.llm.completar") as completar:
            resposta = self.client.post(RESUMO, {"membro": self.aluno.pk})
        self.assertEqual(resposta.status_code, 200)
        completar.assert_not_called()

    def test_resumo_de_outra_academia_404(self):
        resposta = self.client.post(RESUMO, {"membro": self.fora.pk})
        self.assertEqual(resposta.status_code, 404)
        self.assertEqual(resposta.data["detail"], "Registro não encontrado.")

    def test_limite_dos_servicos_de_ia_429(self):
        for _ in range(10):
            self.client.post(TEXTO, {"texto": "a"})
        self.assertEqual(self.client.post(TEXTO, {"texto": "a"}).status_code, 429)
