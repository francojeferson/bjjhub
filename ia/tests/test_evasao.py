import io
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from academia.models import Entrada, Membro
from academia.tests.base import criar_academia, criar_aluno, criar_professor
from ia import evasao, servicos
from ia.models import Amostra

from .base import ModeloTemporario

CABECALHO = "freq_30d;dias_sem_treinar;meses_academia;idade;faixa_ordem;evadiu\n"


def csv(linhas, cabecalho=CABECALHO):
    return io.BytesIO((cabecalho + "".join(linhas)).encode("utf-8-sig"))


class CsvDeEvasaoTest(ModeloTemporario, TestCase):
    def test_csv_valido_substitui_a_tabela_e_apaga_o_modelo(self):
        Amostra.objects.create(**evasao.gerar_dados(1)[0])
        settings.MODELO_EVASAO.write_bytes(b"antigo")
        total = evasao.importar_csv(csv(["12;1;24;30;13;0\n"] * 10 + ["1;40;3;20;0;1\n"] * 10))
        self.assertEqual(total, 20)
        self.assertEqual(Amostra.objects.count(), 20)
        self.assertEqual(Amostra.objects.filter(evadiu=True).count(), 10)
        self.assertFalse(settings.MODELO_EVASAO.exists())

    def test_csv_do_excel_em_portugues_cp1252(self):
        linhas = ["12;1;24;30;13;não\n"] * 10 + ["1;40;3;20;0;sim\n"] * 10
        arquivo = io.BytesIO((CABECALHO + "".join(linhas)).encode("cp1252"))
        self.assertEqual(evasao.importar_csv(arquivo), 20)
        self.assertEqual(Amostra.objects.filter(evadiu=True).count(), 10)

    def test_csv_invalido_nao_altera_a_tabela(self):
        Amostra.objects.create(**evasao.gerar_dados(1)[0])
        validas = ["12;1;24;30;13;0\n"] * 10 + ["1;40;3;20;0;1\n"] * 10
        casos = {
            "coluna errada": csv(validas, cabecalho="a;b;c;d;e;f\n"),
            "valor fora do limite": csv(validas + ["99;1;24;30;13;0\n"]),
            "texto no lugar de número": csv(validas + ["x;1;24;30;13;0\n"]),
            "célula vazia": csv(validas + [";1;24;30;13;0\n"]),
            "classe com poucas linhas": csv(validas[:12]),
            "arquivo vazio": io.BytesIO(b""),
        }
        for nome, arquivo in casos.items():
            with self.subTest(nome), self.assertRaises(ValueError):
                evasao.importar_csv(arquivo)
        self.assertEqual(Amostra.objects.count(), 1)


class TreinoDoModeloTest(ModeloTemporario, TestCase):
    def test_sem_modelo_levanta_erro(self):
        with self.assertRaises(evasao.ModeloNaoTreinado):
            evasao.prever(dict.fromkeys(evasao.CAMPOS, 1))

    def test_treinar_salva_o_modelo_e_reporta_metricas(self):
        Amostra.objects.bulk_create([Amostra(**d) for d in evasao.gerar_dados(300)])
        metricas = evasao.treinar()
        self.assertEqual(metricas["tamanhos"], {"treino": 210, "validacao": 45, "teste": 45})
        self.assertGreater(metricas["acuracia_teste"], 0.7)
        self.assertTrue(settings.MODELO_EVASAO.exists())
        avaliacao = evasao.avaliar()
        self.assertEqual(sum(map(sum, avaliacao["matriz"])), 45)
        self.assertTrue(0.5 < avaliacao["auc_roc"] <= 1)
        self.assertTrue(0 < avaliacao["auc_pr"] <= 1)
        sumido = evasao.prever(
            {
                "freq_30d": 0,
                "dias_sem_treinar": 60,
                "meses_academia": 3,
                "idade": 20,
                "faixa_ordem": 0,
            }
        )
        assiduo = evasao.prever(
            {
                "freq_30d": 14,
                "dias_sem_treinar": 1,
                "meses_academia": 48,
                "idade": 30,
                "faixa_ordem": 13,
            }
        )
        self.assertEqual((sumido[0], assiduo[0]), ("risco", "sem_risco"))
        self.assertGreater(sumido[1], assiduo[1])

    def test_medidas_do_membro_saem_das_entradas(self):
        academia = criar_academia()
        hoje = timezone.localdate()
        membro = criar_aluno(
            academia,
            faixa="azul",
            matriculado_em=hoje - timedelta(days=365),
        )
        for dias in (2, 2, 5, 45):
            Entrada.objects.create(
                membro=membro, liberada=True, momento=timezone.now() - timedelta(days=dias)
            )
        medidas = servicos.medidas_do_membro(membro, hoje)
        self.assertEqual(medidas["freq_30d"], 2)
        self.assertEqual(medidas["dias_sem_treinar"], 2)
        self.assertEqual(medidas["meses_academia"], 12)
        self.assertEqual(medidas["faixa_ordem"], 13)


class TelasDeIaTest(ModeloTemporario, TestCase):
    def setUp(self):
        super().setUp()
        self.academia = criar_academia()
        self.professor = criar_professor(self.academia)
        self.client.force_login(self.professor.usuario)

    def test_baixar_importar_treinar_e_avaliar_pelas_telas(self):
        exemplo = self.client.get(reverse("ia_exemplo_csv"))
        arquivo = io.BytesIO(exemplo.content)
        arquivo.name = "exemplo.csv"
        resposta = self.client.post(reverse("ia_importar"), {"arquivo": arquivo})
        self.assertRedirects(resposta, reverse("ia_inicio"))
        self.assertRedirects(self.client.post(reverse("ia_treinar")), reverse("ia_inicio"))
        for nome in ("ia_inicio", "ia_amostras", "ia_matriz", "ia_roc", "ia_pr", "ia_risco"):
            with self.subTest(nome):
                self.assertEqual(self.client.get(reverse(nome)).status_code, 200)
        inferencia = self.client.post(
            reverse("ia_inferencia"),
            {
                "freq_30d": 0,
                "dias_sem_treinar": 60,
                "meses_academia": 3,
                "idade": 20,
                "faixa_ordem": 0,
            },
        )
        self.assertContains(inferencia, "Risco de evasão")

    def test_avaliacao_sem_modelo_avisa_sem_erro_500(self):
        for nome in ("ia_matriz", "ia_roc", "ia_pr", "ia_risco"):
            with self.subTest(nome):
                self.assertContains(self.client.get(reverse(nome)), "treine o modelo")

    def test_aluno_nao_acessa(self):
        aluno = criar_aluno(self.academia)
        self.client.force_login(aluno.usuario)
        self.assertEqual(self.client.get(reverse("ia_inicio")).status_code, 403)


class PrepararDemoTest(ModeloTemporario, TestCase):
    def test_recusa_sem_debug(self):
        with self.assertRaises(CommandError):
            call_command("preparar_demo", stdout=io.StringIO())
        self.assertEqual(Membro.objects.count(), 0)

    def test_sem_debug_recusa_senha_fraca_e_aceita_uma_forte(self):
        for senha in ("Demo!2026bjj", "123456", "professor"):
            with self.subTest(senha), self.assertRaises(CommandError):
                call_command("preparar_demo", senha=senha, stdout=io.StringIO())
        self.assertEqual(Membro.objects.count(), 0)
        saida = io.StringIO()
        call_command("preparar_demo", senha="Faixa-Azul-no-Tatame-27", stdout=saida)
        self.assertNotIn("Faixa-Azul", saida.getvalue())  # o log da hospedagem não guarda a senha
        usuario = User.objects.get(username="professor")
        self.assertTrue(usuario.check_password("Faixa-Azul-no-Tatame-27"))

    @override_settings(DEBUG=True)
    def test_deixa_o_app_pronto_e_pode_rodar_duas_vezes(self):
        call_command("preparar_demo", stdout=io.StringIO())
        membros, entradas = Membro.objects.count(), Entrada.objects.count()
        call_command("preparar_demo", stdout=io.StringIO())
        self.assertEqual((Membro.objects.count(), Entrada.objects.count()), (membros, entradas))
        self.assertGreater(membros, 10)
        self.assertTrue(settings.MODELO_EVASAO.exists())
        resposta = self.client.post(
            reverse("login"), {"username": "professor", "password": "Demo!2026bjj"}
        )
        self.assertRedirects(resposta, reverse("inicio"))
