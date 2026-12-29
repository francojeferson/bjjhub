from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APITestCase

from academia.models import Membro, Treino
from academia.tests.base import (
    SENHA,
    criar_academia,
    criar_aluno,
    criar_membro,
    criar_professor,
)


class ApiTest(APITestCase):
    def setUp(self):
        cache.clear()  # zera os contadores do limite de requisições
        self.alfa = criar_academia("Academia Alfa")
        self.beta = criar_academia("Academia Beta")
        self.professor = criar_professor(self.alfa)
        self.aluno = criar_aluno(self.alfa, nome="Ana Teste", faixa="azul")
        self.outro = criar_membro(self.beta, "Caio de Outra")

    def como(self, membro):
        self.client.force_authenticate(membro.usuario)

    def test_sem_token_401(self):
        self.assertEqual(self.client.get("/api/v1/membros/").status_code, 401)

    def test_token_com_senha_errada_401_e_certa_200(self):
        url = "/api/v1/auth/token/"
        errada = self.client.post(url, {"username": "prof", "password": "x"})
        self.assertEqual(errada.status_code, 401)
        certa = self.client.post(url, {"username": "prof", "password": SENHA})
        self.assertEqual(certa.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {certa.data['access']}")
        self.assertEqual(self.client.get("/api/v1/membros/").status_code, 200)

    def test_aluno_em_membros_403(self):
        self.como(self.aluno)
        self.assertEqual(self.client.get("/api/v1/membros/").status_code, 403)

    def test_professor_nao_le_membro_de_outra_academia_404(self):
        self.como(self.professor)
        url = f"/api/v1/membros/{self.outro.pk}/"
        self.assertEqual(self.client.get(url).data["detail"], "Registro não encontrado.")
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, {"nome": "x"}).status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)

    def test_dados_invalidos_400_com_campo(self):
        self.como(self.professor)
        resposta = self.client.post(
            "/api/v1/membros/",
            {"nome": "Sem data", "nascimento": "2999-01-01", "faixa": "rosa", "graus": 9},
        )
        self.assertEqual(resposta.status_code, 400)
        self.assertEqual(set(resposta.data), {"nascimento", "faixa", "graus"})

    def test_professor_cria_membro_na_propria_academia(self):
        self.como(self.professor)
        resposta = self.client.post(
            "/api/v1/membros/", {"nome": "Novo", "nascimento": "2001-02-03", "faixa": "branca"}
        )
        self.assertEqual(resposta.status_code, 201)
        self.assertEqual(Membro.objects.get(nome="Novo").academia, self.alfa)

    def test_filtro_busca_ordenacao_e_paginacao(self):
        for i in range(12):
            criar_membro(self.alfa, f"Roxa {i:02d}", faixa="roxa")
        self.como(self.professor)
        pagina = self.client.get("/api/v1/membros/", {"faixa": "roxa", "ordering": "-nome"}).data
        self.assertEqual(pagina["count"], 12)
        self.assertEqual(len(pagina["results"]), 10)
        self.assertEqual(pagina["results"][0]["nome"], "Roxa 11")
        busca = self.client.get("/api/v1/membros/", {"search": "Ana"}).data
        self.assertEqual([m["nome"] for m in busca["results"]], ["Ana Teste"])

    def test_aluno_cria_o_proprio_treino_sem_informar_membro(self):
        self.como(self.aluno)
        resposta = self.client.post("/api/v1/treinos/", {"tipo": "aula", "tep": 6})
        self.assertEqual(resposta.status_code, 201)
        self.assertEqual(Treino.objects.get().membro, self.aluno)

    def test_aluno_nao_cria_treino_para_outro(self):
        self.como(self.aluno)
        for alvo in (self.professor.pk, self.outro.pk):
            resposta = self.client.post("/api/v1/treinos/", {"tipo": "aula", "membro": alvo})
            self.assertEqual(resposta.status_code, 400)
        self.assertEqual(Treino.objects.count(), 0)

    def test_cada_um_ve_so_os_treinos_permitidos(self):
        do_aluno = Treino.objects.create(membro=self.aluno)
        do_professor = Treino.objects.create(membro=self.professor)
        de_fora = Treino.objects.create(membro=self.outro)
        self.como(self.aluno)
        ids = {t["id"] for t in self.client.get("/api/v1/treinos/").data["results"]}
        self.assertEqual(ids, {do_aluno.pk})
        self.assertEqual(self.client.get(f"/api/v1/treinos/{de_fora.pk}/").status_code, 404)
        self.como(self.professor)
        ids = {t["id"] for t in self.client.get("/api/v1/treinos/").data["results"]}
        self.assertEqual(ids, {do_aluno.pk, do_professor.pk})

    def test_tep_fora_da_escala_400(self):
        self.como(self.aluno)
        resposta = self.client.post("/api/v1/treinos/", {"tipo": "aula", "tep": 11})
        self.assertEqual(resposta.status_code, 400)
        self.assertIn("tep", resposta.data)

    def test_log_registra_rota_e_status_sem_o_corpo(self):
        self.como(self.aluno)
        with self.assertLogs("bjjhub.api", "INFO") as log:
            self.client.post("/api/v1/treinos/", {"tipo": "aula", "notas": "segredo-joelho"})
        texto = "\n".join(log.output)
        self.assertIn("POST /api/v1/treinos/ 201", texto)
        self.assertIn(f"usuario={self.aluno.usuario_id}", texto)
        self.assertNotIn("segredo-joelho", texto)

    def test_limite_de_requisicoes_sem_login_429(self):
        for _ in range(10):
            self.client.post("/api/v1/auth/token/", {"username": "a", "password": "b"})
        resposta = self.client.post("/api/v1/auth/token/", {"username": "a", "password": "b"})
        self.assertEqual(resposta.status_code, 429)

    def test_schema_e_swagger_respondem_200(self):
        self.assertEqual(self.client.get(reverse("schema")).status_code, 200)
        self.assertEqual(self.client.get(reverse("swagger")).status_code, 200)
