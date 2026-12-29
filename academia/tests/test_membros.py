from datetime import date, datetime, timedelta

from django.contrib.admin.sites import site
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from academia.acesso import GRUPO_ALUNO
from academia.models import Entrada, Membro
from academia.servicos import presencas_na_faixa

from .base import SENHA, criar_academia, criar_aluno, criar_membro, criar_professor


class CadastroDeMembrosTest(TestCase):
    def setUp(self):
        self.alfa = criar_academia("Academia Alfa")
        self.beta = criar_academia("Academia Beta")
        self.professor = criar_professor(self.alfa)
        self.ana = criar_membro(self.alfa, "Ana Teste", faixa="azul")
        self.outro = criar_membro(self.beta, "Caio de Outra", faixa="azul")

    def entrar_como_professor(self):
        self.client.force_login(self.professor.usuario)

    def test_lista_so_mostra_a_propria_academia(self):
        self.entrar_como_professor()
        resposta = self.client.get(reverse("membro_lista"))
        self.assertContains(resposta, "Ana Teste")
        self.assertNotContains(resposta, "Caio de Outra")

    def test_editar_membro_de_outra_academia_da_404(self):
        self.entrar_como_professor()
        for nome in ("membro_editar", "membro_excluir"):
            resposta = self.client.get(reverse(nome, args=[self.outro.pk]))
            self.assertEqual(resposta.status_code, 404)

    def test_aluno_recebe_403_no_cadastro(self):
        aluno = criar_aluno(self.alfa)
        self.client.force_login(aluno.usuario)
        self.assertEqual(self.client.get(reverse("membro_lista")).status_code, 403)

    def test_admin_sem_membro_recebe_403_com_mensagem(self):
        admin = User.objects.create_superuser("root", password=SENHA)
        self.client.force_login(admin)
        resposta = self.client.get(reverse("membro_lista"))
        self.assertContains(resposta, "não está ligada a um membro", status_code=403)
        self.assertEqual(self.client.get(reverse("inicio")).status_code, 200)

    def test_sem_login_vai_para_a_tela_de_entrada(self):
        resposta = self.client.get(reverse("membro_lista"))
        self.assertEqual(resposta.status_code, 302)
        self.assertIn(reverse("login"), resposta.url)

    def test_busca_por_nome_e_filtro_por_faixa(self):
        criar_membro(self.alfa, "Bruno Roxa", faixa="roxa")
        self.entrar_como_professor()
        busca = self.client.get(reverse("membro_lista"), {"q": "bruno"})
        self.assertContains(busca, "Bruno Roxa")
        self.assertNotContains(busca, "Ana Teste")
        filtro = self.client.get(reverse("membro_lista"), {"faixa": "azul"})
        self.assertContains(filtro, "Ana Teste")
        self.assertNotContains(filtro, "Bruno Roxa")

    def test_criar_membro_com_conta_cria_usuario_no_grupo_aluno(self):
        self.entrar_como_professor()
        resposta = self.client.post(
            reverse("membro_criar"),
            {
                "nome": "Davi Novo",
                "nascimento": "2000-01-31",
                "faixa": "branca",
                "graus": 0,
                "faixa_desde": "2026-01-01",
                "presencas_anteriores": 3,
                "matriculado_em": "2026-01-01",
                "ativo": "on",
                "usuario_login": "davi",
                "senha_inicial": SENHA,
            },
        )
        self.assertRedirects(resposta, reverse("membro_lista"))
        membro = Membro.objects.get(nome="Davi Novo")
        self.assertEqual(membro.academia, self.alfa)
        self.assertEqual(list(membro.usuario.groups.values_list("name", flat=True)), [GRUPO_ALUNO])

    def test_senha_inicial_fraca_nao_cria_nada(self):
        self.entrar_como_professor()
        resposta = self.client.post(
            reverse("membro_criar"),
            {
                "nome": "Eva Fraca",
                "nascimento": "2000-01-31",
                "faixa": "branca",
                "graus": 0,
                "faixa_desde": "2026-01-01",
                "presencas_anteriores": 0,
                "matriculado_em": "2026-01-01",
                "usuario_login": "eva",
                "senha_inicial": "123",
            },
        )
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(Membro.objects.filter(nome="Eva Fraca").exists())
        self.assertFalse(User.objects.filter(username="eva").exists())

    def test_presencas_somam_saldo_e_dias_distintos_desde_a_faixa(self):
        self.ana.faixa_desde = date(2026, 3, 1)
        self.ana.presencas_anteriores = 10
        self.ana.save()
        meio_dia = timezone.make_aware(datetime(2026, 3, 5, 12, 0))
        for momento, liberada in (
            (meio_dia, True),
            (meio_dia + timedelta(hours=6), True),  # mesmo dia
            (meio_dia + timedelta(days=1), True),
            (meio_dia + timedelta(days=2), False),  # bloqueada
            (meio_dia - timedelta(days=30), True),  # antes da faixa
        ):
            Entrada.objects.create(membro=self.ana, momento=momento, liberada=liberada)
        self.assertEqual(presencas_na_faixa(self.ana), 12)


class AdminDeMembrosTest(TestCase):
    def setUp(self):
        self.academia = criar_academia()
        self.admin = site._registry[Membro]

    def test_coluna_idade_do_admin_usa_data_de_nascimento(self):
        hoje = date.today()
        membro = criar_membro(self.academia, nascimento=date(hoje.year - 30, 1, 1))
        self.assertIn("idade", self.admin.list_display)
        self.assertEqual(self.admin.idade(membro), 30)

    def test_acoes_ativar_e_inativar(self):
        criar_membro(self.academia)
        nomes = [getattr(acao, "__name__", acao) for acao in self.admin.actions]
        self.assertEqual(nomes, ["ativar", "inativar"])
        self.admin.actions[1](self.admin, None, Membro.objects.all())
        self.assertFalse(Membro.objects.get().ativo)
        self.admin.actions[0](self.admin, None, Membro.objects.all())
        self.assertTrue(Membro.objects.get().ativo)
