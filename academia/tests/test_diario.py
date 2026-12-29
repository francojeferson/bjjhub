import io
import json
from datetime import timedelta
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from academia import regras, servicos
from academia.models import AmostraFC, RegistroExercicio, Treino

from .base import criar_academia, criar_aluno, criar_professor

BOA, RUIM = (8, 3, 6), (7, 3, 6)  # (TTP, TDP, TEP)


class RegrasDoTreinoTest(SimpleTestCase):
    def test_frequencia_cardiaca_maxima(self):
        self.assertAlmostEqual(regras.fc_maxima(35), 181.8, delta=0.1)

    def test_progressao_pede_tres_sessoes_boas(self):
        self.assertFalse(regras.sugerir_progressao([BOA, BOA]))
        self.assertTrue(regras.sugerir_progressao([BOA, BOA, BOA]))
        self.assertTrue(regras.sugerir_progressao([BOA, BOA, BOA, RUIM]))  # só as 3 últimas
        for pior in (RUIM, (8, 4, 6), (8, 3, 5), (None, 3, 6)):
            self.assertFalse(regras.sugerir_progressao([BOA, pior, BOA]))


class DiarioTest(TestCase):
    def setUp(self):
        self.academia = criar_academia()
        self.professor = criar_professor(self.academia)
        self.aluno = criar_aluno(self.academia)
        self.colega = criar_aluno(self.academia, login="colega")
        self.de_fora = criar_professor(criar_academia("Beta"), login="prof_beta")
        self.client.force_login(self.aluno.usuario)

    def condicionamento(self, intensidade="alta", **taxas):
        return Treino.objects.create(
            membro=self.aluno, tipo="condicionamento", intensidade=intensidade, **taxas
        )

    def formulario(self, **dados):
        base = {
            "data": str(timezone.localdate()),
            "tipo": "aula",
            "intensidade": "",
            "notas": "",
            "exercicios-TOTAL_FORMS": "6",
            "exercicios-INITIAL_FORMS": "0",
            "exercicios-MIN_NUM_FORMS": "0",
            "exercicios-MAX_NUM_FORMS": "6",
        }
        for indice, (valor, _) in enumerate(RegistroExercicio.Exercicio.choices):
            base[f"exercicios-{indice}-exercicio"] = valor
            base[f"exercicios-{indice}-nivel"] = "1"
        return {**base, **dados}

    def test_salvar_condicionamento_usa_a_media_dos_exercicios(self):
        dados = self.formulario(tipo="condicionamento", intensidade="alta")
        for indice, ttp in ((0, 8), (1, 10)):
            dados.update(
                {
                    f"exercicios-{indice}-repeticoes": "12",
                    f"exercicios-{indice}-tep": "7",
                    f"exercicios-{indice}-ttp": str(ttp),
                    f"exercicios-{indice}-tdp": "2",
                }
            )
        resposta = self.client.post(reverse("treino_novo"), dados)
        treino = Treino.objects.get()
        self.assertRedirects(resposta, reverse("treino", args=[treino.pk]))
        self.assertEqual(treino.exercicios.count(), 2)
        self.assertEqual(servicos.taxas(treino), (7.0, 9.0, 2.0))
        self.assertContains(self.client.get(reverse("treino", args=[treino.pk])), "Sprawl", count=0)

    def test_data_no_futuro_e_recusada(self):
        amanha = str(timezone.localdate() + timedelta(days=1))
        self.client.post(reverse("treino_novo"), self.formulario(data=amanha))
        self.assertEqual(Treino.objects.count(), 0)

    def test_preencher_por_relato_nao_grava(self):
        sugestao = {"tipo": "aula", "intensidade": "alta", "tep": 8, "ttp": 7, "tdp": 3}
        with patch("ia.llm.completar", return_value=json.dumps(sugestao)):
            resposta = self.client.post(
                reverse("treino_novo"), {"acao": "preencher", "relato": "treino pesado"}
            )
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.context["form"]["tep"].value(), 8)
        self.assertEqual(resposta.context["form"]["notas"].value(), "treino pesado")
        self.assertEqual(Treino.objects.count(), 0)

    def test_preencher_sem_chave_mostra_aviso(self):
        resposta = self.client.post(
            reverse("treino_novo"), {"acao": "preencher", "relato": "treino leve"}
        )
        self.assertContains(resposta, "GROQ_API_KEY")

    def test_so_o_dono_e_o_professor_da_academia_abrem_o_treino(self):
        treino = self.condicionamento()
        url = reverse("treino", args=[treino.pk])
        for membro, status in (
            (self.aluno, 200),
            (self.professor, 200),
            (self.colega, 404),
            (self.de_fora, 404),
        ):
            self.client.force_login(membro.usuario)
            self.assertEqual(self.client.get(url).status_code, status, membro.nome)

    def test_diario_de_outro_membro_e_so_para_o_professor(self):
        url = reverse("diario_membro", args=[self.aluno.pk])
        for membro, status in ((self.professor, 200), (self.colega, 404), (self.de_fora, 404)):
            self.client.force_login(membro.usuario)
            self.assertEqual(self.client.get(url).status_code, status, membro.nome)

    def test_professor_registra_para_o_aluno(self):
        self.client.force_login(self.professor.usuario)
        self.client.post(reverse("treino_novo_membro", args=[self.aluno.pk]), self.formulario())
        self.assertEqual(Treino.objects.get().membro, self.aluno)

    def test_sugestao_de_progressao_ignora_sessoes_leves(self):
        for _ in range(3):
            self.condicionamento(ttp=9, tdp=2, tep=7)
        self.condicionamento("baixa", ttp=9, tdp=2, tep=3)
        resposta = self.client.get(reverse("diario"))
        self.assertContains(resposta, "aumentar uma variável")

    def test_txt_de_frequencia_cardiaca_e_tudo_ou_nada(self):
        treino = self.condicionamento()
        for conteudo in (b"120\n999\n", b"120\nabc\n", b"", b"\xff\xfe\x00"):
            with self.subTest(conteudo), self.assertRaises(ValueError):
                servicos.importar_fc(treino, io.BytesIO(conteudo))
        self.assertEqual(AmostraFC.objects.count(), 0)
        self.assertEqual(servicos.importar_fc(treino, io.BytesIO(b"120\r\n\r\n150\r\n")), 2)
        self.assertEqual(servicos.importar_fc(treino, io.BytesIO(b"130\n")), 1)
        self.assertEqual(list(treino.amostras_fc.values_list("bpm", flat=True)), [130])
        resposta = self.client.get(reverse("treino", args=[treino.pk]))
        self.assertContains(resposta, "plotly")
