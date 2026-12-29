"""Regressões apontadas pela revisão final."""

import io
import random
import tempfile
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework.test import APITestCase

from academia import servicos
from academia.models import Conteudo, Entrada, Membro, RegistroExercicio, Situacao, Treino

from .base import SENHA, criar_academia, criar_aluno, criar_membro, criar_professor


class ApiNaoVazaTest(APITestCase):
    def setUp(self):
        cache.clear()
        self.aluno = criar_aluno(criar_academia("Alfa"))
        self.fora = criar_membro(criar_academia("Beta"), "Nome Secreto")
        Treino.objects.create(membro=self.fora)
        self.client.force_authenticate(self.aluno.usuario)

    def test_pedido_de_html_nao_lista_membros(self):
        resposta = self.client.get("/api/v1/treinos/", HTTP_ACCEPT="text/html")
        self.assertNotIn("Nome Secreto", resposta.content.decode())
        self.assertNotIn("text/html", resposta.get("Content-Type", ""))

    def test_filtro_por_membro_nao_revela_quais_ids_existem(self):
        respostas = [
            self.client.get("/api/v1/treinos/", {"membro": pk}) for pk in (self.fora.pk, 999999)
        ]
        self.assertEqual([r.status_code for r in respostas], [200, 200])
        self.assertEqual([r.data["count"] for r in respostas], [0, 0])


class ApiPublicadaTest(APITestCase):
    def setUp(self):
        cache.clear()
        self.professor = criar_professor(criar_academia())

    def test_cabecalho_forjado_nao_escapa_do_limite(self):
        codigos = [
            self.client.post(
                "/api/v1/auth/token/",
                {"username": "x", "password": "y"},
                HTTP_X_FORWARDED_FOR=f"10.0.0.{i}",
            ).status_code
            for i in range(11)
        ]
        self.assertEqual(codigos[-1], 429)

    def test_erros_de_login_em_portugues(self):
        resposta = self.client.post(
            "/api/v1/auth/token/", {"username": "prof", "password": "errada"}
        )
        self.assertEqual(resposta.status_code, 401)
        self.assertNotIn("No active account", str(resposta.data))
        self.client.credentials(HTTP_AUTHORIZATION="Bearer lixo")
        invalido = str(self.client.get("/api/v1/membros/").data)
        self.assertNotIn("Given token", invalido)

    def test_treino_no_futuro_400(self):
        self.client.force_authenticate(self.professor.usuario)
        amanha = timezone.localdate() + timedelta(days=1)
        resposta = self.client.post("/api/v1/treinos/", {"tipo": "aula", "data": str(amanha)})
        self.assertEqual(resposta.status_code, 400)

    def test_trocar_de_faixa_pela_api_zera_a_contagem(self):
        self.client.force_authenticate(self.professor.usuario)
        membro = criar_membro(
            self.professor.academia,
            faixa="azul",
            faixa_desde=date(2022, 1, 1),
            presencas_anteriores=200,
        )
        self.client.patch(f"/api/v1/membros/{membro.pk}/", {"faixa": "roxa"})
        membro.refresh_from_db()
        self.assertEqual(
            (membro.faixa_desde, membro.presencas_anteriores), (timezone.localdate(), 0)
        )


class BloqueioDeSenhaTest(TestCase):
    def test_tela_de_bloqueio_em_portugues(self):
        criar_professor(criar_academia())
        for _ in range(6):
            resposta = self.client.post(reverse("login"), {"username": "prof", "password": "x"})
        self.assertContains(resposta, "Muitas tentativas", status_code=429)


class CadastroTest(TestCase):
    def setUp(self):
        self.academia = criar_academia()
        self.professor = criar_professor(self.academia)
        self.client.force_login(self.professor.usuario)

    def test_troca_de_faixa_respeita_data_e_saldo_informados(self):
        membro = criar_membro(
            self.academia,
            faixa="azul",
            graus=3,
            faixa_desde=date(2022, 1, 1),
            presencas_anteriores=200,
        )
        membro.faixa = "roxa"
        membro.faixa_desde = date(2026, 5, 1)
        membro.presencas_anteriores = 12
        membro.save()
        membro.refresh_from_db()
        self.assertEqual(
            (membro.faixa_desde, membro.presencas_anteriores, membro.graus),
            (date(2026, 5, 1), 12, 0),
        )
        membro.nome = "Outro Nome"  # sem trocar a faixa, nada zera
        membro.save()
        membro.refresh_from_db()
        self.assertEqual(membro.presencas_anteriores, 12)

    def test_mudar_o_nome_apaga_a_conferencia_de_faixa_preta(self):
        membro = criar_membro(
            self.academia,
            faixa="preta",
            situacao_faixa_preta=Situacao.VALIDO,
            conferido_em=timezone.now(),
        )
        membro.nome = "Nome de Campeão"
        membro.save()
        membro.refresh_from_db()
        self.assertEqual((membro.situacao_faixa_preta, membro.conferido_em), ("", None))

    def test_datas_no_futuro_sao_recusadas(self):
        dados = {
            "nome": "Futuro",
            "nascimento": "2000-01-01",
            "faixa": "azul",
            "graus": 0,
            "faixa_desde": "9999-12-31",
            "presencas_anteriores": 0,
            "matriculado_em": "2026-01-01",
        }
        resposta = self.client.post(reverse("membro_criar"), dados)
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Membro.objects.filter(nome="Futuro").exists())

    def test_parametros_estranhos_nao_derrubam(self):
        for data in ("0001-01-01", "9999-12-31"):
            with self.subTest(data):
                resposta = self.client.get(reverse("presencas_csv"), {"fim": data})
                self.assertEqual(resposta.status_code, 200)
                resposta = self.client.get(reverse("entradas"), {"data": data})
                self.assertEqual(resposta.status_code, 200)
        resposta = self.client.post(reverse("entrada_lancar"), {"membro": "²"})
        self.assertRedirects(resposta, reverse("entradas"))
        self.assertEqual(Entrada.objects.count(), 0)

    def test_excluir_membro_apaga_a_conta_e_as_fotos(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        with override_settings(MEDIA_ROOT=pasta.name):
            aluno = criar_aluno(self.academia, login="sai")
            entrada = Entrada(membro=aluno, liberada=True)
            entrada.foto.save("a.jpg", SimpleUploadedFile("a.jpg", b"x"), save=True)
            caminho = Path(entrada.foto.path)
            with self.captureOnCommitCallbacks(execute=True):
                self.client.post(reverse("membro_excluir", args=[aluno.pk]))
            self.assertFalse(User.objects.filter(username="sai").exists())
            self.assertFalse(caminho.exists())

    def test_excluir_membro_preserva_conta_de_administrador(self):
        admin = User.objects.create_superuser("chefe", password=SENHA)
        membro = criar_membro(self.academia, usuario=admin)
        membro.delete()
        self.assertTrue(User.objects.filter(username="chefe").exists())

    def test_exercicios_em_treino_que_nao_e_condicionamento_dao_erro(self):
        dados = {
            "data": str(timezone.localdate()),
            "tipo": "aula",
            "intensidade": "",
            "notas": "",
            "exercicios-TOTAL_FORMS": "1",
            "exercicios-INITIAL_FORMS": "0",
            "exercicios-MIN_NUM_FORMS": "0",
            "exercicios-MAX_NUM_FORMS": "6",
            "exercicios-0-exercicio": "compressao",
            "exercicios-0-nivel": "1",
            "exercicios-0-repeticoes": "10",
            "exercicios-0-tep": "7",
            "exercicios-0-ttp": "8",
            "exercicios-0-tdp": "2",
        }
        resposta = self.client.post(reverse("treino_novo"), dados)
        self.assertContains(resposta, "Condicionamento")
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual((Treino.objects.count(), RegistroExercicio.objects.count()), (0, 0))


class FotoMaliciosaTest(TestCase):
    def test_imagem_enorme_e_recusada_antes_de_ser_aberta(self):
        saida = io.BytesIO()
        Image.new("RGB", (40, 40)).save(saida, "PNG")
        arquivo = SimpleUploadedFile("g.png", saida.getvalue())
        with patch("academia.servicos.PIXELS_MAXIMOS", 100), self.assertRaises(ValueError):
            servicos.processar_foto(arquivo)

    def test_png_corrompido_vira_erro_de_imagem(self):
        saida = io.BytesIO()
        pontos = random.Random(1).randbytes(400 * 400 * 3)  # ruído: gera vários blocos IDAT
        Image.frombytes("RGB", (400, 400), pontos).save(saida, "PNG")
        dados = saida.getvalue()
        segundo = dados.index(b"IDAT", dados.index(b"IDAT") + 4)
        estragado = dados[:segundo] + b"ID\x00T" + dados[segundo + 4 :]
        with self.assertRaises(ValueError):
            servicos.processar_foto(SimpleUploadedFile("c.png", estragado))


class VideoGrandeTest(TestCase):
    def test_pedido_sem_fim_e_entregue_em_partes(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        (Path(pasta.name) / "v.mp4").write_bytes(b"a" * 100)
        conteudo = Conteudo.objects.create(titulo="V", arquivo="v.mp4")
        self.client.force_login(criar_aluno(criar_academia()).usuario)
        with (
            override_settings(MIDIA_DIR=Path(pasta.name)),
            patch("academia.videos.MAXIMO_POR_PEDIDO", 16),
        ):
            resposta = self.client.get(
                reverse("video_arquivo", args=[conteudo.pk]), headers={"Range": "bytes=0-"}
            )
            corpo = b"".join(resposta.streaming_content)
            resposta.close()
        self.assertEqual((resposta.status_code, len(corpo)), (206, 16))
        self.assertEqual(resposta["Content-Range"], "bytes 0-15/100")
