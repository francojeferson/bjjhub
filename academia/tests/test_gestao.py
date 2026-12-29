"""Responsável do menor, histórico de graduação, grau sugerido e turmas."""

import io
from datetime import date, time

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from academia import regras, servicos
from academia.models import Entrada, Graduacao, Membro, Turma

from .base import criar_academia, criar_aluno, criar_membro, criar_professor

NASCEU_HA_10 = date(timezone.localdate().year - 10, 1, 1)


class ResponsavelDoMenorTest(TestCase):
    def setUp(self):
        self.academia = criar_academia()
        self.professor = criar_professor(self.academia)

    def test_tela_exige_nome_e_contato(self):
        self.client.force_login(self.professor.usuario)
        dados = {
            "nome": "Bia", "nascimento": NASCEU_HA_10.isoformat(), "faixa": "cinza", "graus": 0,
            "faixa_desde": "2026-01-01", "presencas_anteriores": 0, "matriculado_em": "2026-01-01",
            "responsavel_nome": "Mãe da Bia",
        }  # fmt: skip
        self.assertContains(self.client.post(reverse("membro_criar"), dados), "responsável")
        dados["responsavel_contato"] = "62 90000-0000"
        self.client.post(reverse("membro_criar"), dados)
        self.assertEqual(Membro.objects.get(nome="Bia").responsavel_nome, "Mãe da Bia")

    def test_csv_e_api_aplicam_a_mesma_regra(self):
        cabecalho = "nome;nascimento;faixa;graus;faixa_desde;presencas_anteriores;plano_valido_ate"
        linha = f"Bia;{NASCEU_HA_10:%d/%m/%Y};cinza;0;;;"
        with self.assertRaisesMessage(ValueError, "responsável"):
            servicos.importar_membros(io.BytesIO(f"{cabecalho}\n{linha}\n".encode()), self.academia)
        completo = f"{cabecalho};responsavel_nome;responsavel_contato\n{linha};Mãe;629\n"
        servicos.importar_membros(io.BytesIO(completo.encode()), self.academia)
        api = APIClient()
        api.force_authenticate(self.professor.usuario)
        novo = {"nome": "Leo", "nascimento": NASCEU_HA_10.isoformat(), "faixa": "branca"}
        resposta = api.post("/api/v1/membros/", novo)
        self.assertEqual(resposta.status_code, 400)
        self.assertIn("responsavel_nome", resposta.data)
        novo.update(responsavel_nome="Pai", responsavel_contato="629")
        self.assertEqual(api.post("/api/v1/membros/", novo).status_code, 201)


class HistoricoDeGraduacaoTest(TestCase):
    def test_grava_troca_de_faixa_e_de_grau_e_aparece_no_diario(self):
        aluno = criar_aluno(criar_academia(), faixa="azul", faixa_desde=date(2025, 1, 1))
        aluno.nome = "Outro nome"
        aluno.save()
        self.assertFalse(Graduacao.objects.exists())
        aluno.graus = 1
        aluno.save()
        aluno.faixa = "roxa"
        aluno.save()
        historico = list(aluno.graduacoes.values_list("faixa", "graus", "data"))
        hoje = timezone.localdate()
        self.assertEqual(historico, [("roxa", 0, hoje), ("azul", 1, hoje)])
        self.client.force_login(aluno.usuario)
        self.assertContains(self.client.get(reverse("diario")), "Histórico de graduações")


class GrauTest(SimpleTestCase):
    def test_quatro_graus_dividem_a_meta_da_faixa(self):
        casos = [
            # faixa, idade, graus, presenças, grau sugerido
            ("azul", 30, 0, 12, None),
            ("azul", 30, 0, 13, 1),
            ("azul", 30, 1, 25, None),
            ("azul", 30, 1, 26, 2),
            ("azul", 30, 3, 52, 4),
            ("azul", 30, 4, 999, None),
            ("preta", 30, 0, 999, None),
            ("cinza", 10, 0, 999, None),
        ]
        for faixa, idade, graus, presencas, esperado in casos:
            with self.subTest(faixa=faixa, graus=graus, presencas=presencas):
                self.assertEqual(regras.proximo_grau(faixa, idade, graus, presencas), esperado)


class GrauNaTelaTest(TestCase):
    def test_tela_de_graduacao_mostra_o_grau(self):
        academia = criar_academia()
        professor = criar_professor(academia)
        criar_membro(academia, "Pronta", faixa="azul", graus=1, presencas_anteriores=26)
        self.client.force_login(professor.usuario)
        self.assertContains(self.client.get(reverse("graduacao")), "2º grau")


class TurmaDoHorarioTest(SimpleTestCase):
    def test_vale_de_30_minutos_antes_ate_o_fim(self):
        noite = Turma(nome="Noite", dia=0, inicio=time(19), fim=time(20, 30))
        for hora, dentro in ((time(18, 29), False), (time(18, 30), True),
                             (time(20, 30), True), (time(20, 31), False)):  # fmt: skip
            with self.subTest(hora=hora):
                self.assertEqual(regras.turma_do_horario([noite], hora) is noite, dentro)


class TurmaTest(TestCase):
    def setUp(self):
        self.academia = criar_academia(latitude=-16.6869, longitude=-49.2648)
        self.professor = criar_professor(self.academia)
        self.aluno = criar_aluno(self.academia)

    def turma_de_hoje(self, academia=None):
        return Turma.objects.create(
            academia=academia or self.academia,
            nome="Dia todo",
            dia=timezone.localdate().weekday(),
            inicio=time(0),
            fim=time(23, 59),
        )

    def test_check_in_e_lancamento_ligam_a_entrada_a_turma(self):
        turma = self.turma_de_hoje()
        self.client.force_login(self.aluno.usuario)
        self.assertContains(self.client.get(reverse("checkin")), "Dia todo")
        self.client.post(
            reverse("checkin"), {"latitude": "-16.6869", "longitude": "-49.2648", "precisao": "5"}
        )
        self.client.force_login(self.professor.usuario)
        self.client.post(reverse("entrada_lancar"), {"membro": self.aluno.pk})
        self.assertEqual(list(Entrada.objects.values_list("turma", flat=True)), [turma.pk] * 2)

    def test_professor_cria_e_exclui_e_o_aluno_so_ve(self):
        self.client.force_login(self.professor.usuario)
        dados = {"nome": "Manhã", "dia": 1, "inicio": "07:00", "fim": "08:30", "vagas": 20}
        self.client.post(reverse("turmas"), dados)
        self.client.post(reverse("turmas"), {**dados, "nome": "Invertida", "fim": "06:00"})
        self.assertEqual(list(Turma.objects.values_list("nome", flat=True)), ["Manhã"])
        fora = self.turma_de_hoje(criar_academia("Beta"))
        self.assertEqual(
            self.client.post(reverse("turma_excluir", args=[fora.pk])).status_code, 404
        )
        self.client.force_login(self.aluno.usuario)
        tela = self.client.get(reverse("turmas"))
        self.assertContains(tela, "Manhã")
        self.assertNotContains(tela, "Dia todo")
        self.assertEqual(self.client.post(reverse("turmas"), dados).status_code, 403)
        manha = Turma.objects.get(nome="Manhã")
        url = reverse("turma_excluir", args=[manha.pk])
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.professor.usuario)
        self.client.post(url)
        self.assertFalse(Turma.objects.filter(pk=manha.pk).exists())

    def test_modelo_recusa_fim_antes_do_inicio(self):
        turma = Turma(academia=self.academia, nome="X", dia=0, inicio=time(9), fim=time(9))
        with self.assertRaises(ValidationError):
            turma.full_clean()


class FaixaAntesDoGrauTest(TestCase):
    def test_quem_ja_pode_trocar_de_faixa_nao_aparece_para_grau(self):
        academia = criar_academia()
        professor = criar_professor(academia)
        criar_membro(
            academia,
            "Elegível",
            faixa="azul",
            faixa_desde=date(2020, 1, 1),
            presencas_anteriores=65,
        )
        self.client.force_login(professor.usuario)
        self.assertNotContains(self.client.get(reverse("graduacao")), "º grau")


class RevisaoTest(TestCase):
    def setUp(self):
        self.academia = criar_academia()

    def test_clique_duplo_em_trancar_continua_trancado(self):
        professor = criar_professor(self.academia)
        aluno = criar_membro(self.academia)
        self.client.force_login(professor.usuario)
        for _ in range(2):
            self.client.post(reverse("trancamento", args=[aluno.pk]), {"acao": "trancar"})
        aluno.refresh_from_db()
        self.assertEqual(aluno.trancado_desde, timezone.localdate())
        self.client.post(reverse("trancamento", args=[aluno.pk]), {"acao": "destrancar"})
        aluno.refresh_from_db()
        self.assertIsNone(aluno.trancado_desde)
