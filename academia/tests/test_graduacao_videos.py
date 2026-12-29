import io
import tempfile
from datetime import date
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from academia import regras
from academia.models import Conteudo

from .base import criar_academia, criar_aluno, criar_membro, criar_professor

HOJE = date(2026, 12, 29)


def avaliar(faixa, idade, desde=date(2020, 1, 1), presencas=100):
    return regras.elegibilidade(faixa, date(HOJE.year - idade, 6, 1), desde, presencas, HOJE)


class ElegibilidadeTest(SimpleTestCase):
    def test_tabela_de_casos(self):
        faz_23_meses, faz_24_meses = date(2025, 1, 30), date(2024, 12, 29)
        casos = [
            # faixa, idade, na faixa desde, presenças, próxima, elegível
            ("branca", 20, HOJE, 35, "azul", True),
            ("branca", 20, HOJE, 34, "azul", False),
            ("azul", 17, HOJE, 65, "roxa", True),  # sem tempo mínimo antes dos 18
            ("azul", 20, faz_23_meses, 65, "roxa", False),
            ("azul", 20, faz_24_meses, 65, "roxa", True),
            ("roxa", 17, date(2020, 1, 1), 75, "marrom", False),  # marrom a partir de 18
            ("roxa", 20, date(2025, 6, 29), 75, "marrom", True),
            ("marrom", 18, date(2020, 1, 1), 85, "preta", False),  # preta a partir de 19
            ("marrom", 25, date(2025, 12, 29), 85, "preta", True),
            ("marrom", 25, date(2025, 12, 30), 85, "preta", False),
            ("preta", 30, date(2020, 1, 1), 999, None, False),
            ("branca", 5, HOJE, 0, "cinza-branca", True),  # infantil: só a idade
            ("amarela-preta", 9, HOJE, 0, "laranja-branca", False),
            ("verde-preta", 15, HOJE, 0, None, False),
            ("verde", 16, HOJE, 35, "azul", True),
        ]
        for faixa, idade, desde, presencas, proxima, elegivel in casos:
            with self.subTest(faixa=faixa, idade=idade, desde=desde, presencas=presencas):
                resultado = avaliar(faixa, idade, desde, presencas)
                self.assertEqual((resultado.proxima, resultado.elegivel), (proxima, elegivel))

    def test_motivos_explicam_o_que_falta(self):
        motivos = " ".join(avaliar("azul", 20, date(2026, 1, 1), 41).motivos)
        self.assertIn("41 de 65", motivos)
        self.assertIn("01/01/2028", motivos)


class GraduacaoTest(TestCase):
    def test_tela_lista_so_a_propria_academia(self):
        alfa = criar_academia("Alfa")
        professor = criar_professor(alfa)
        criar_membro(alfa, "Pronta Teste", presencas_anteriores=40)
        criar_membro(criar_academia("Beta"), "De Fora", presencas_anteriores=40)
        self.client.force_login(professor.usuario)
        resposta = self.client.get(reverse("graduacao"))
        self.assertContains(resposta, "Pronta Teste")
        self.assertNotContains(resposta, "De Fora")


class VideoTest(TestCase):
    CONTEUDO = bytes(range(256)) * 4  # 1024 bytes

    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name) / "midia"
        (self.raiz / "bjj-bruno-malfacine-guarda" / "assets").mkdir(parents=True)
        (
            self.raiz / "condicionamento-tatico-bjj" / "assets" / "movimentos" / "01-aquecimento"
        ).mkdir(parents=True)
        self.video = self.raiz / "bjj-bruno-malfacine-guarda/assets/0101-raspagem-basica.mp4"
        self.video.write_bytes(self.CONTEUDO)
        (
            self.raiz / "condicionamento-tatico-bjj/assets/movimentos/01-aquecimento/ponte.mp4"
        ).write_bytes(b"x")
        (Path(pasta.name) / "segredo.txt").write_text("fora da pasta")
        ajuste = override_settings(MIDIA_DIR=self.raiz)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        self.aluno = criar_aluno(criar_academia())
        self.client.force_login(self.aluno.usuario)

    def criar(self, arquivo="bjj-bruno-malfacine-guarda/assets/0101-raspagem-basica.mp4"):
        conteudo = Conteudo.objects.create(titulo="Vídeo", arquivo=arquivo)
        return reverse("video_arquivo", args=[conteudo.pk])

    def baixar(self, url, faixa=None):
        cabecalhos = {"Range": faixa} if faixa else {}
        resposta = self.client.get(url, headers=cabecalhos)
        corpo = b"".join(resposta.streaming_content) if resposta.streaming else resposta.content
        resposta.close()
        return resposta, corpo

    def test_arquivo_inteiro_e_pedidos_parciais(self):
        url = self.criar()
        resposta, corpo = self.baixar(url)
        self.assertEqual((resposta.status_code, corpo), (200, self.CONTEUDO))
        self.assertEqual(resposta["Accept-Ranges"], "bytes")
        for faixa, trecho, cabecalho in (
            ("bytes=0-9", self.CONTEUDO[:10], "bytes 0-9/1024"),
            ("bytes=1000-", self.CONTEUDO[1000:], "bytes 1000-1023/1024"),
            ("bytes=-4", self.CONTEUDO[-4:], "bytes 1020-1023/1024"),
            ("bytes=10-99999", self.CONTEUDO[10:], "bytes 10-1023/1024"),
        ):
            with self.subTest(faixa):
                resposta, corpo = self.baixar(url, faixa)
                self.assertEqual((resposta.status_code, corpo), (206, trecho))
                self.assertEqual(resposta["Content-Range"], cabecalho)
                self.assertEqual(int(resposta["Content-Length"]), len(trecho))

    def test_faixa_impossivel_416(self):
        url = self.criar()
        for faixa in ("bytes=2000-", "bytes=9-3", "bytes=-0"):
            with self.subTest(faixa):
                resposta, _ = self.baixar(url, faixa)
                self.assertEqual(resposta.status_code, 416)

    def test_caminho_fora_da_pasta_ou_ausente_404(self):
        for arquivo in ("../segredo.txt", str(self.raiz.parent / "segredo.txt"), "nada.mp4", ""):
            with self.subTest(arquivo):
                self.assertEqual(self.client.get(self.criar(arquivo)).status_code, 404)

    def test_exige_login_e_lista_avisa_quando_falta_o_arquivo(self):
        url = self.criar("nada.mp4")
        self.assertContains(self.client.get(reverse("videos")), "não está disponível")
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_importar_videos_registra_uma_vez(self):
        for _ in range(2):
            call_command("importar_videos", stdout=io.StringIO())
        dados = sorted(Conteudo.objects.values_list("serie", "titulo"))
        self.assertEqual(
            dados,
            [("condicionamento", "Aquecimento: Ponte"), ("guarda", "Raspagem basica")],
        )

    def test_importar_sem_pasta_configurada_falha_com_mensagem(self):
        with override_settings(MIDIA_DIR=None), self.assertRaises(CommandError):
            call_command("importar_videos", stdout=io.StringIO())
