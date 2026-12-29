import io
import tempfile
from datetime import date, timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from academia import regras, servicos
from academia.models import Entrada, Membro

from .base import criar_academia, criar_aluno, criar_membro, criar_professor

LAT, LON = -16.6869, -49.2648
HOJE = date(2026, 12, 29)


def imagem(formato="JPEG", tamanho=(3000, 2000), **extra):
    saida = io.BytesIO()
    Image.new("RGB", tamanho, "navy").save(saida, formato, **extra)
    return SimpleUploadedFile("Minha Foto.jpg", saida.getvalue(), content_type="image/jpeg")


class RegrasTest(SimpleTestCase):
    def avaliar(self, **mudancas):
        dados = {
            "ativo": True,
            "plano_valido_ate": HOJE,
            "hoje": HOJE,
            "distancia": 30.0,
            "precisao": 10.0,
            "raio": 150,
        }
        return regras.avaliar_checkin(**{**dados, **mudancas})

    def test_libera_dentro_do_raio_e_com_plano_no_ultimo_dia(self):
        self.assertEqual(self.avaliar(), (True, ""))
        self.assertEqual(self.avaliar(plano_valido_ate=None), (True, ""))

    def test_ordem_das_regras(self):
        tudo_errado = {
            "ativo": False,
            "plano_valido_ate": HOJE - timedelta(days=15),
            "distancia": None,
        }
        self.assertIn("inativa", self.avaliar(**tudo_errado)[1])
        self.assertIn("14/12/2026", self.avaliar(**{**tudo_errado, "ativo": True})[1])
        self.assertIn("localização", self.avaliar(distancia=None)[1])
        self.assertIn("academia ainda não", self.avaliar(distancia=None, raio=None)[1])

    def test_margem_do_gps_vai_ate_100_metros(self):
        self.assertTrue(self.avaliar(distancia=240.0, precisao=90.0)[0])
        self.assertFalse(self.avaliar(distancia=251.0, precisao=5000.0)[0])
        self.assertIn("251 m", self.avaliar(distancia=251.0, precisao=5000.0)[1])
        self.assertFalse(self.avaliar(distancia=151.0, precisao=None)[0])

    def test_distancia(self):
        self.assertAlmostEqual(regras.distancia_m(LAT, LON, LAT, LON), 0)
        self.assertAlmostEqual(regras.distancia_m(LAT, LON, LAT + 0.001, LON), 111, delta=1)

    def test_coordenadas_invalidas_viram_nada(self):
        for texto in ("", None, "abc", "nan", "inf", "-inf", "91", "1e999"):
            with self.subTest(texto=texto):
                self.assertIsNone(regras.numero(texto, 90))
        self.assertEqual(regras.numero("-16.5", 90), -16.5)


class CheckinTest(TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        ajuste = override_settings(MEDIA_ROOT=pasta.name)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        self.academia = criar_academia(latitude=LAT, longitude=LON)
        self.professor = criar_professor(self.academia)
        self.aluno = criar_aluno(self.academia)
        self.client.force_login(self.aluno.usuario)

    def enviar(self, **dados):
        dados = {"latitude": str(LAT), "longitude": str(LON), "precisao": "10", **dados}
        return self.client.post(reverse("checkin"), dados, follow=True)

    def test_check_in_liberado_nao_grava_coordenadas(self):
        resposta = self.enviar()
        self.assertContains(resposta, "LIBERADO")
        entrada = Entrada.objects.get()
        self.assertEqual((entrada.liberada, entrada.distancia_m), (True, 0))
        campos = {campo.name for campo in Entrada._meta.fields}
        self.assertFalse(campos & {"latitude", "longitude"})

    def test_localizacao_maliciosa_bloqueia_sem_erro_500(self):
        casos = [
            {"latitude": "", "longitude": ""},
            {"latitude": "abc"},
            {"latitude": "nan", "longitude": "inf"},
            {"latitude": "999"},
        ]
        for dados in casos:
            with self.subTest(dados=dados):
                self.assertContains(self.enviar(**dados), "BLOQUEADO")
        self.assertEqual(Entrada.objects.filter(liberada=True).count(), 0)

    def test_precisao_invalida_nao_da_margem_de_gps(self):
        fora = str(LAT + 0.0018)  # cerca de 200 m
        for precisao in ("", "-5", "inf", "nan", "1e999"):
            with self.subTest(precisao=precisao):
                self.assertContains(self.enviar(latitude=fora, precisao=precisao), "BLOQUEADO")
                self.assertContains(self.enviar(precisao=precisao), "LIBERADO")
        self.assertContains(self.enviar(latitude=fora, precisao="80"), "LIBERADO")

    def test_foto_e_regravada_sem_metadados_e_reduzida(self):
        exif = Image.Exif()
        exif[0x010F] = "Fabricante Secreto"
        self.enviar(foto=imagem(exif=exif.tobytes()))
        entrada = Entrada.objects.get()
        self.assertNotIn("Minha", entrada.foto.name)
        with Image.open(entrada.foto.path) as gravada:
            self.assertLessEqual(max(gravada.size), 1280)
            self.assertEqual(dict(gravada.getexif()), {})

    def test_arquivo_que_nao_e_imagem_nao_cria_entrada(self):
        falso = SimpleUploadedFile("x.jpg", b"<script>", content_type="image/jpeg")
        resposta = self.enviar(foto=falso)
        self.assertContains(resposta, "imagem")
        self.assertEqual(Entrada.objects.count(), 0)

    def test_foto_so_para_o_aluno_e_o_professor_da_academia(self):
        self.enviar(foto=imagem(tamanho=(10, 10)))
        url = reverse("entrada_foto", args=[Entrada.objects.get().pk])
        for usuario in (self.aluno.usuario, self.professor.usuario):
            self.client.force_login(usuario)
            resposta = self.client.get(url)
            self.assertEqual(resposta.status_code, 200)
            resposta.close()  # no Windows, a foto aberta impede apagar a pasta temporária
        colega = criar_aluno(self.academia, login="colega")
        outra = criar_professor(criar_academia("Beta"), login="prof_beta")
        for usuario in (colega.usuario, outra.usuario):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_resultado_de_outro_membro_404(self):
        entrada = Entrada.objects.create(membro=self.professor, liberada=True)
        resposta = self.client.get(reverse("checkin_resultado", args=[entrada.pk]))
        self.assertEqual(resposta.status_code, 404)


class TelasDoProfessorTest(TestCase):
    def setUp(self):
        self.academia = criar_academia()
        self.professor = criar_professor(self.academia)
        self.ana = criar_membro(self.academia, "Ana Teste", faixa="azul")
        self.fora = criar_membro(criar_academia("Beta"), "Caio de Outra")
        self.client.force_login(self.professor.usuario)

    def test_lancar_entrada_manual(self):
        resposta = self.client.post(reverse("entrada_lancar"), {"membro": self.ana.pk})
        self.assertRedirects(resposta, reverse("entradas"))
        entrada = Entrada.objects.get()
        self.assertEqual(entrada.lancada_por, self.professor.usuario)
        self.assertTrue(entrada.liberada)
        self.client.post(reverse("entrada_lancar"), {"membro": self.fora.pk})
        self.assertEqual(Entrada.objects.count(), 1)

    def test_lista_de_entradas_do_dia(self):
        Entrada.objects.create(membro=self.ana, liberada=False, motivo="Plano vencido.")
        Entrada.objects.create(membro=self.fora, liberada=True)
        resposta = self.client.get(reverse("entradas"))
        self.assertContains(resposta, "Plano vencido.")
        self.assertNotContains(resposta, "Caio de Outra")
        self.assertEqual(self.client.get(reverse("entradas"), {"data": "lixo"}).status_code, 200)

    def test_gravar_a_localizacao_da_academia(self):
        url = reverse("academia_local")
        self.client.post(url, {"latitude": "nan", "longitude": "0", "raio_m": "150"})
        self.academia.refresh_from_db()
        self.assertIsNone(self.academia.latitude)
        self.client.post(url, {"latitude": str(LAT), "longitude": str(LON), "raio_m": "200"})
        self.academia.refresh_from_db()
        self.assertEqual((self.academia.latitude, self.academia.raio_m), (LAT, 200))

    def test_exportar_presencas(self):
        for _ in range(2):
            Entrada.objects.create(membro=self.ana, liberada=True)
        perigoso = criar_membro(self.academia, "=SOMA(A1)")
        Entrada.objects.create(membro=perigoso, liberada=True)
        Entrada.objects.create(membro=self.fora, liberada=True)
        resposta = self.client.get(reverse("presencas_csv"))
        self.assertEqual(resposta["Content-Type"], "text/csv; charset=utf-8")
        texto = resposta.content.decode("utf-8-sig")
        linhas = texto.strip().splitlines()
        self.assertEqual(linhas[0], "data;membro;faixa;entradas")
        hoje = f"{timezone.localdate():%d/%m/%Y}"
        self.assertIn(f"{hoje};Ana Teste;Azul;2", linhas)
        self.assertIn("'=SOMA(A1)", texto)
        self.assertNotIn("Caio", texto)


class ImportarMembrosTest(TestCase):
    CABECALHO = "nome;nascimento;faixa;graus;faixa_desde;presencas_anteriores;plano_valido_ate\n"

    def setUp(self):
        self.academia = criar_academia()

    def importar(self, linhas):
        conteudo = (self.CABECALHO + linhas).encode("utf-8-sig")
        return servicos.importar_membros(io.BytesIO(conteudo), self.academia)

    def test_csv_do_excel_em_portugues(self):
        completo = self.CABECALHO.strip() + ";responsavel_nome;responsavel_contato\n"
        linhas = (
            "José Álvares;31/01/1990;Azul;2;2025-03-01;40;;;\n"
            "Lia Moça;2016-05-05;Cinza e branca;;;;31/12/2027;Mãe da Lia;629\n"
        )
        arquivo = io.BytesIO((completo + linhas).encode("cp1252"))
        total = servicos.importar_membros(arquivo, self.academia)
        self.assertEqual(total, 2)
        jose = Membro.objects.get(nome="José Álvares")
        self.assertEqual((jose.nascimento, jose.faixa, jose.graus), (date(1990, 1, 31), "azul", 2))
        self.assertEqual(jose.matriculado_em, date(2025, 3, 1))
        lia = Membro.objects.get(nome="Lia Moça")
        self.assertEqual((lia.faixa, lia.plano_valido_ate), ("cinza-branca", date(2027, 12, 31)))

    def test_uma_linha_errada_nao_grava_nada(self):
        boa = "Boa;01/01/2000;azul;0;01/01/2025;0;\n"
        for ruim in (
            "Ruim;31/02/2000;azul;0;;;\n",
            "Ruim;01/01/2000;rosa;0;;;\n",
            "Ruim;01/01/2000;azul;9;;;\n",
            ";01/01/2000;azul;0;;;\n",
            "Ruim;01/01/2999;azul;0;;;\n",
            boa,  # repetida
        ):
            with self.subTest(ruim=ruim), self.assertRaises(ValueError) as erro:
                self.importar(boa + ruim)
            self.assertIn("Linha 3", str(erro.exception))
        self.assertEqual(Membro.objects.count(), 0)

    def test_colunas_erradas_e_reimportacao(self):
        with self.assertRaises(ValueError):
            servicos.importar_membros(io.BytesIO(b"a;b\n1;2\n"), self.academia)
        self.importar("Boa;01/01/2000;azul;0;;;\n")
        with self.assertRaises(ValueError):
            self.importar("Boa;01/01/2000;azul;0;;;\n")
        self.assertEqual(Membro.objects.count(), 1)


class MetaDePresencaTest(TestCase):
    def test_depois_da_meta_o_check_in_nao_conta_aula_91_de_65(self):
        academia = criar_academia(latitude=LAT, longitude=LON)
        aluno = criar_aluno(academia, faixa="azul", presencas_anteriores=90)
        self.client.force_login(aluno.usuario)
        dados = {"latitude": str(LAT), "longitude": str(LON), "precisao": "10"}
        resposta = self.client.post(reverse("checkin"), dados, follow=True)
        self.assertContains(resposta, "meta de 65 atingida")
        self.assertNotContains(resposta, "Aula 91 de 65")
