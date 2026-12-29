import binascii
import io
from datetime import timedelta
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from academia import servicos
from academia.models import Entrada, Pagamento
from academia.pix import codigo_pix

from .base import criar_academia, criar_aluno, criar_membro, criar_professor

# Exemplo do manual de iniciação do Pix (Banco Central), com o código final publicado lá.
EXEMPLO_DO_BANCO_CENTRAL = (
    "00020126580014br.gov.bcb.pix0136123e4567-e12b-12d1-a456-426655440000"
    "5204000053039865802BR5913Fulano de Tal6008BRASILIA62070503***63041D3D"
)


class CodigoPixTest(SimpleTestCase):
    def test_reproduz_o_exemplo_do_banco_central(self):
        codigo = codigo_pix("123e4567-e12b-12d1-a456-426655440000", "Fulano de Tal", "BRASILIA")
        self.assertEqual(codigo, EXEMPLO_DO_BANCO_CENTRAL)

    def test_valor_acentos_e_limites_de_tamanho(self):
        codigo = codigo_pix(
            "chave@exemplo.com",
            "Academia São João do Tatame Muito Longa",
            "São José dos Campos",
            Decimal(150),
        )
        self.assertIn("5406150.00", codigo)
        self.assertIn("5925Academia Sao Joao do Tata", codigo)
        self.assertIn("6015Sao Jose dos Ca", codigo)
        self.assertEqual(codigo[-4:], f"{binascii.crc_hqx(codigo[:-4].encode(), 0xFFFF):04X}")


class PixNaTelaTest(TestCase):
    PIX = {"pix_chave": "chave@exemplo.com", "pix_nome": "Alfa", "pix_cidade": "Goiania"}

    def setUp(self):
        self.academia = criar_academia()
        self.professor = criar_professor(self.academia)
        self.aluno = criar_aluno(self.academia, plano_valido_ate=timezone.localdate())

    def test_professor_grava_a_chave_e_o_aluno_ve_o_codigo_com_o_valor(self):
        Pagamento.objects.create(
            membro=self.aluno, valor=130, forma="pix", valido_ate=timezone.localdate()
        )
        self.client.force_login(self.professor.usuario)
        self.client.post(reverse("academia_pix"), self.PIX)
        self.client.force_login(self.aluno.usuario)
        resposta = self.client.get(reverse("mensalidade"))
        self.assertContains(resposta, "br.gov.bcb.pix")
        self.assertContains(resposta, "5406130.00")

    def test_sem_chave_para_menor_ou_sem_cobranca_nao_ha_codigo(self):
        self.client.force_login(self.aluno.usuario)
        self.assertNotContains(self.client.get(reverse("mensalidade")), "br.gov.bcb.pix")
        for campo, valor in self.PIX.items():
            setattr(self.academia, campo, valor)
        self.academia.save()
        for mudanca in (
            {"plano_valido_ate": None},
            {"nascimento": timezone.localdate() - timedelta(days=3650)},
        ):
            with self.subTest(mudanca):
                self.aluno.refresh_from_db()
                for campo, valor in mudanca.items():
                    setattr(self.aluno, campo, valor)
                self.aluno.save()
                self.assertNotContains(self.client.get(reverse("mensalidade")), "br.gov.bcb.pix")

    def test_chave_incompleta_e_aluno_nao_gravam(self):
        self.client.force_login(self.professor.usuario)
        self.client.post(reverse("academia_pix"), {"pix_chave": "x@y.com"})
        self.client.force_login(self.aluno.usuario)
        self.assertEqual(self.client.post(reverse("academia_pix"), self.PIX).status_code, 403)
        self.academia.refresh_from_db()
        self.assertEqual(self.academia.pix_chave, "")


class ChamadaPorTxtTest(TestCase):
    def setUp(self):
        self.academia = criar_academia()
        self.professor = criar_professor(self.academia)
        self.ana = criar_membro(self.academia, "Ana Júlia Teste")
        self.devedor = criar_membro(
            self.academia,
            "Davi Devedor",
            plano_valido_ate=timezone.localdate() - timedelta(days=20),
        )
        criar_membro(criar_academia("Beta"), "De Fora")

    def chamada(self, texto):
        arquivo = io.BytesIO(texto.encode())
        return servicos.importar_chamada(arquivo, self.academia, self.professor.usuario)

    def test_nomes_viram_entradas_com_o_mesmo_bloqueio_e_sem_repetir(self):
        self.assertEqual(self.chamada("ana julia teste\r\n\r\nDavi Devedor\r\n"), (1, 1))
        self.assertTrue(Entrada.objects.get(membro=self.ana).liberada)
        self.assertFalse(Entrada.objects.get(membro=self.devedor).liberada)
        self.assertEqual(self.chamada("Ana Júlia Teste\n"), (0, 0))
        self.assertEqual(Entrada.objects.count(), 2)

    def test_um_nome_errado_nao_grava_nada(self):
        criar_membro(self.academia, "Homônimo")
        criar_membro(self.academia, "Homônimo")
        for texto, trecho in (
            ("Ana Júlia Teste\nDe Fora\n", "Linha 2"),
            ("Homônimo\n", "mais de um"),
            ("", "nenhum nome"),
        ):
            with self.subTest(texto), self.assertRaisesMessage(ValueError, trecho):
                self.chamada(texto)
        self.assertEqual(Entrada.objects.count(), 0)

    def test_tela_envia_o_arquivo(self):
        self.client.force_login(self.professor.usuario)
        arquivo = io.BytesIO(b"Ana Julia Teste\nDavi Devedor\n")
        arquivo.name = "chamada.txt"
        resposta = self.client.post(reverse("chamada"), {"arquivo": arquivo}, follow=True)
        self.assertContains(resposta, "1 presença e 1 bloqueio")


class QrCodeDoPixTest(TestCase):
    QR = '<img src="data:image/svg+xml'

    def setUp(self):
        self.academia = criar_academia(
            pix_chave="chave@exemplo.com", pix_nome="Alfa", pix_cidade="Goiania"
        )
        self.professor = criar_professor(self.academia)
        self.aluno = criar_aluno(self.academia, plano_valido_ate=timezone.localdate())

    def test_aluno_ve_o_qr_junto_do_codigo(self):
        self.client.force_login(self.aluno.usuario)
        resposta = self.client.get(reverse("mensalidade"))
        self.assertContains(resposta, self.QR)
        self.assertContains(resposta, 'alt="QR code do Pix"')

    def test_professor_confere_a_chave_na_tela_da_academia(self):
        self.client.force_login(self.professor.usuario)
        resposta = self.client.get(reverse("academia"))
        self.assertContains(resposta, self.QR)
        self.assertContains(resposta, "br.gov.bcb.pix")
        self.academia.pix_chave = ""
        self.academia.save()
        resposta = self.client.get(reverse("academia"))
        self.assertNotContains(resposta, self.QR)
        self.assertNotContains(resposta, "br.gov.bcb.pix")
