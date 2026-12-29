from datetime import date, timedelta
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from academia import regras, servicos
from academia.models import Entrada, Pagamento

from .base import criar_academia, criar_aluno, criar_membro, criar_professor

HOJE = date(2026, 12, 29)
LOCAL = {"latitude": "-16.6869", "longitude": "-49.2648", "precisao": "10"}


def atrasado(dias):
    return timezone.localdate() - timedelta(days=dias)


class RegraDeAtrasoTest(SimpleTestCase):
    def test_avisa_no_dia_7_e_bloqueia_no_dia_15(self):
        casos = [(0, False, False), (6, False, False), (7, True, False), (14, True, False),
                 (15, False, True), (90, False, True)]  # fmt: skip
        for dias, avisa, bloqueia in casos:
            vencimento = HOJE - timedelta(days=dias)
            with self.subTest(dias=dias):
                self.assertEqual(bool(regras.aviso_de_atraso(vencimento, HOJE)), avisa)
                self.assertEqual(bool(regras.impedimento(True, None, vencimento, HOJE)), bloqueia)

    def test_sem_vencimento_nao_cobra_e_trancado_nao_treina(self):
        self.assertEqual(regras.impedimento(True, None, None, HOJE), "")
        self.assertEqual(regras.aviso_de_atraso(None, HOJE), "")
        self.assertIn("trancada", regras.impedimento(True, HOJE, None, HOJE))


class CheckinComMensalidadeTest(TestCase):
    def setUp(self):
        academia = criar_academia(latitude=-16.6869, longitude=-49.2648)
        self.aluno = criar_aluno(academia, nascimento=date(1995, 1, 1))
        self.client.force_login(self.aluno.usuario)

    def checkin(self, dias):
        self.aluno.plano_valido_ate = atrasado(dias)
        self.aluno.save()
        return self.client.post(reverse("checkin"), LOCAL, follow=True)

    def test_libera_com_aviso_e_depois_bloqueia(self):
        self.assertNotContains(self.checkin(6), "Mensalidade vencida")
        resposta = self.checkin(8)
        self.assertContains(resposta, "LIBERADO")
        self.assertContains(resposta, "Mensalidade vencida há 8 dias")
        resposta = self.checkin(15)
        self.assertContains(resposta, "BLOQUEADO")
        self.assertContains(resposta, "Mensalidade vencida")

    def test_menor_nao_ve_a_cobranca(self):
        self.aluno.nascimento = date(timezone.localdate().year - 10, 1, 1)
        resposta = self.checkin(20)
        self.assertContains(resposta, "BLOQUEADO")
        self.assertContains(resposta, "responsável")
        self.assertNotContains(resposta, "Mensalidade vencida")


class CobrancaTest(TestCase):
    def setUp(self):
        self.academia = criar_academia()
        self.professor = criar_professor(self.academia)
        self.ana = criar_membro(self.academia, "Ana Teste", plano_valido_ate=date(2026, 12, 10))
        self.fora = criar_membro(criar_academia("Beta"), "Caio de Outra")
        self.client.force_login(self.professor.usuario)

    def recebi(self, membro, vencimento="2026-12-10", meses=1, valor="150.00"):
        dados = {"valor": valor, "forma": "pix", "meses": meses, "vencimento": vencimento}
        return self.client.post(reverse("pagamento_novo", args=[membro.pk]), dados, follow=True)

    def test_recebi_estende_a_partir_do_vencimento_e_guarda_o_historico(self):
        self.recebi(self.ana, meses=2)
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.plano_valido_ate, date(2027, 2, 10))
        pagamento = Pagamento.objects.get()
        self.assertEqual(
            (pagamento.valor, pagamento.forma, pagamento.valido_ate, pagamento.registrado_por),
            (Decimal("150.00"), "pix", date(2027, 2, 10), self.professor.usuario),
        )

    def test_clique_duplo_registra_um_so(self):
        self.recebi(self.ana)
        resposta = self.recebi(self.ana)
        self.assertContains(resposta, "já foi registrado")
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.plano_valido_ate, date(2027, 1, 10))
        self.assertEqual(Pagamento.objects.count(), 1)

    def test_primeiro_pagamento_parte_de_hoje(self):
        novo = criar_membro(self.academia, "Novo")
        self.recebi(novo, vencimento="")
        novo.refresh_from_db()
        self.assertGreater(novo.plano_valido_ate, timezone.localdate() + timedelta(days=27))

    def test_valores_invalidos_e_outra_academia(self):
        for dados in ({"valor": "-1"}, {"valor": "abc"}, {"meses": 0}, {"meses": 13}):
            with self.subTest(dados):
                self.recebi(self.ana, **dados)
        self.assertEqual(self.recebi(self.fora, vencimento="").status_code, 404)
        self.assertEqual(Pagamento.objects.count(), 0)

    def test_aluno_nao_registra_pagamento_e_so_ve_o_proprio(self):
        aluno = criar_aluno(self.academia)
        Pagamento.objects.create(membro=self.ana, valor=999, forma="pix", meses=1, valido_ate=HOJE)
        self.client.force_login(aluno.usuario)
        self.assertEqual(self.recebi(self.ana).status_code, 403)
        self.assertEqual(self.client.get(reverse("cobranca")).status_code, 403)
        resposta = self.client.get(reverse("mensalidade"))
        self.assertContains(resposta, "Sem cobrança")
        self.assertNotContains(resposta, "999")

    def test_tela_de_cobranca_mostra_so_a_propria_academia(self):
        resposta = self.client.get(reverse("cobranca"))
        self.assertContains(resposta, "Ana Teste")
        self.assertNotContains(resposta, "Caio de Outra")

    def test_lancamento_manual_respeita_o_bloqueio(self):
        self.ana.plano_valido_ate = atrasado(15)
        self.ana.save()
        resposta = self.client.post(reverse("entrada_lancar"), {"membro": self.ana.pk}, follow=True)
        self.assertContains(resposta, "Mensalidade vencida")
        self.assertEqual(Entrada.objects.filter(liberada=True).count(), 0)
        self.assertFalse(Entrada.objects.get().liberada)
        self.ana.plano_valido_ate = atrasado(14)
        self.ana.save()
        self.client.post(reverse("entrada_lancar"), {"membro": self.ana.pk})
        self.assertEqual(Entrada.objects.filter(liberada=True).count(), 1)


class TrancamentoTest(TestCase):
    def setUp(self):
        self.academia = criar_academia()
        self.professor = criar_professor(self.academia)
        self.ana = criar_membro(self.academia, "Ana Teste", plano_valido_ate=atrasado(3))
        self.client.force_login(self.professor.usuario)

    def test_destrancar_devolve_os_dias_parados(self):
        self.client.post(reverse("trancamento", args=[self.ana.pk]))
        self.ana.refresh_from_db()
        self.assertEqual(self.ana.trancado_desde, timezone.localdate())
        servicos.alternar_trancamento(self.ana, hoje=timezone.localdate() + timedelta(days=30))
        self.ana.refresh_from_db()
        self.assertIsNone(self.ana.trancado_desde)
        self.assertEqual(self.ana.plano_valido_ate, atrasado(3) + timedelta(days=30))

    def test_trancado_nao_entra_pelo_lancamento(self):
        self.client.post(reverse("trancamento", args=[self.ana.pk]))
        self.client.post(reverse("entrada_lancar"), {"membro": self.ana.pk})
        self.assertFalse(Entrada.objects.get().liberada)
