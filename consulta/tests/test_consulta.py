import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from rest_framework.test import APITestCase

from academia.models import Situacao
from academia.tests.base import criar_academia, criar_membro, criar_professor
from consulta import fontes, servicos


def pretas(*nomes, total=None):
    itens = [
        {"id": str(i), "attributes": {"name": n, "belt": "black-4", "academy": f"Equipe {i}"}}
        for i, n in enumerate(nomes, start=1)
    ]
    contagem = len(itens) if total is None else total
    return json.dumps({"data": itens, "meta": {"recordCount": contagem}}).encode()


def equipes(*nomes, total=None):
    itens = [
        {"id": i, "name": n, "city": "São José", "responsible": "Fulano", "federationAbbr": "CBJJ"}
        for i, n in enumerate(nomes, start=10)
    ]
    contagem = len(itens) if total is None else total
    return json.dumps({"list": itens, "pagination": {"totalRecords": contagem}}).encode()


def respondendo(*corpos, **por_fonte):
    """Substitui a rede: um corpo (ou erro) por chamada, ou um por domínio."""
    fila = list(corpos)

    def abrir(url):
        if por_fonte:
            corpo = por_fonte["cbjj" if "cbjj.com.br" in url else "ibjjf"]
        else:
            corpo = fila.pop(0) if len(fila) > 1 else fila[0]
        if isinstance(corpo, Exception):
            raise corpo
        return corpo

    return patch("consulta.fontes._abrir", side_effect=abrir)


def ibjjf_preta(termo):
    return fontes.consultar("faixa_preta", termo)[0]


class SituacoesTest(SimpleTestCase):
    def test_um_unico_registro_com_todas_as_palavras_e_valido(self):
        with respondendo(pretas("Bruno da Silva Malfacine")):
            resultado = ibjjf_preta("bruno malfacine")
        self.assertEqual(resultado.situacao, Situacao.VALIDO)
        self.assertEqual(resultado.candidatos[0]["faixa"], "Preta 4º grau")
        self.assertEqual(resultado.candidatos[0]["equipe"], "Equipe 1")

    def test_dois_registros_sao_varios(self):
        with respondendo(pretas("João Carlos Souza", "João Pedro Souza")):
            self.assertEqual(ibjjf_preta("joão souza").situacao, Situacao.VARIOS)

    def test_uma_palavra_lista_candidatos_sem_veredito(self):
        with respondendo(pretas("Bruno da Silva Malfacine")):
            self.assertEqual(ibjjf_preta("malfacine").situacao, Situacao.CANDIDATOS)

    def test_mais_paginas_sem_correspondencia_pede_refino(self):
        with respondendo(pretas("Outro Nome", total=40)):
            self.assertEqual(ibjjf_preta("joao silva").situacao, Situacao.REFINE)

    def test_sem_correspondencia_e_nao_encontrado(self):
        with respondendo(pretas()):
            self.assertEqual(ibjjf_preta("marker test").situacao, Situacao.NAO_ENCONTRADO)

    def test_falha_de_rede_e_resposta_quebrada_sao_indisponivel(self):
        erros = [
            URLError("sem rede"),
            HTTPError("u", 500, "erro", {}, None),
            TimeoutError(),
            b"<html>404</html>",
            b'{"outro": 1}',
            b'{"data": "x", "meta": {"recordCount": 1}}',
            b'{"data": [{}], "meta": {"recordCount": 1}}',
        ]
        for erro in erros:
            with self.subTest(repr(erro)[:40]), respondendo(erro):
                resultado = ibjjf_preta("bruno malfacine")
                self.assertEqual(resultado.situacao, Situacao.INDISPONIVEL)
                self.assertEqual(resultado.candidatos, [])

    def test_cbjj_nao_tem_consulta_de_faixa_preta(self):
        with respondendo(pretas("Ana Souza")) as rede:
            cbjj = fontes.consultar("faixa_preta", "ana souza")[1]
        self.assertEqual((cbjj.fonte, cbjj.situacao), ("CBJJ", Situacao.SEM_CONSULTA))
        self.assertEqual(rede.call_count, 1)

    def test_nome_ignora_acento_maiuscula_e_hifen(self):
        with respondendo(equipes("Alliance Jiu-Jitsu São José")):
            resultado = fontes.consultar("equipe", "ALLIANCE jiu jitsu sao jose")[0]
        self.assertEqual(resultado.situacao, Situacao.VALIDO)

    def test_resultado_que_so_casa_pela_cidade_nao_e_valido(self):
        with respondendo(equipes("Academia Ivan")):
            resultado = fontes.consultar("equipe", "sao jose")[0]
        self.assertEqual(resultado.situacao, Situacao.NAO_ENCONTRADO)

    def test_pedaco_de_palavra_nao_corresponde(self):
        with respondendo(pretas("Mariana Silva")):
            self.assertEqual(ibjjf_preta("ana silva").situacao, Situacao.NAO_ENCONTRADO)

    def test_termo_curto_ou_tipo_desconhecido_sao_recusados(self):
        for tipo, termo in (("equipe", "ab"), ("equipe", "   "), ("atleta", "abcdef")):
            with self.subTest(termo=termo), self.assertRaises(ValueError):
                fontes.consultar(tipo, termo)


class RedirecionamentoTest(SimpleTestCase):
    def test_redirecionamento_nao_e_seguido(self):
        class Redireciona(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", "/404")
                self.end_headers()

            def log_message(self, *args):
                pass

        servidor = HTTPServer(("127.0.0.1", 0), Redireciona)
        self.addCleanup(servidor.server_close)
        threading.Thread(target=servidor.handle_request, daemon=True).start()
        with self.assertRaises(HTTPError):
            fontes._abrir(f"http://127.0.0.1:{servidor.server_port}/x")


class CarimboTest(TestCase):
    def setUp(self):
        cache.clear()
        self.academia = criar_academia("Alliance Jiu Jitsu")
        self.professor = criar_professor(self.academia, faixa="preta")

    def test_conferir_grava_situacao_fonte_e_registro(self):
        falha, achou = URLError("x"), equipes("Alliance Jiu Jitsu")
        with respondendo(ibjjf=falha, cbjj=achou):
            servicos.conferir_academia(self.academia)
        self.academia.refresh_from_db()
        self.assertEqual(
            (self.academia.situacao, self.academia.fonte, self.academia.registro_externo),
            (Situacao.VALIDO, "CBJJ", 10),
        )
        self.assertIsNotNone(self.academia.conferida_em)

    def test_fonte_indisponivel_nao_apaga_situacao_gravada(self):
        self.academia.situacao = Situacao.VALIDO
        self.academia.save()
        with respondendo(ibjjf=URLError("x"), cbjj=equipes()):
            self.assertFalse(servicos.conferir_academia(self.academia))
        self.academia.refresh_from_db()
        self.assertEqual(self.academia.situacao, Situacao.VALIDO)

    def test_conferir_faixa_preta_do_membro(self):
        membro = criar_membro(self.academia, "Bruno Malfacine", faixa="preta")
        with respondendo(pretas("Bruno da Silva Malfacine")):
            servicos.conferir_faixa_preta(membro)
        membro.refresh_from_db()
        self.assertEqual(membro.situacao_faixa_preta, Situacao.VALIDO)

    def test_tela_de_consulta_mostra_o_veredito(self):
        self.client.force_login(self.professor.usuario)
        with respondendo(pretas("Bruno da Silva Malfacine")):
            resposta = self.client.get(
                reverse("consulta"), {"tipo": "faixa_preta", "termo": "bruno malfacine"}
            )
        self.assertContains(resposta, "VÁLIDO")
        self.assertContains(resposta, "SEM CONSULTA")

    def test_tela_exige_login_e_recusa_termo_curto(self):
        self.assertEqual(self.client.get(reverse("consulta")).status_code, 302)
        self.client.force_login(self.professor.usuario)
        with respondendo(pretas()) as rede:
            resposta = self.client.get(reverse("consulta"), {"tipo": "equipe", "termo": "ab"})
        self.assertContains(resposta, "3 caracteres")
        rede.assert_not_called()

    def test_botoes_de_conferir_sao_do_professor_da_academia(self):
        fora = criar_membro(criar_academia("Beta"), "Outro", faixa="preta")
        self.client.force_login(self.professor.usuario)
        resposta = self.client.post(reverse("conferir_membro", args=[fora.pk]))
        self.assertEqual(resposta.status_code, 404)
        with respondendo(equipes("Alliance Jiu Jitsu")):
            resposta = self.client.post(reverse("conferir_academia"))
        self.assertRedirects(resposta, reverse("academia"))
        self.assertContains(self.client.get(reverse("academia")), "VÁLIDO")


class ApiDeConsultaTest(APITestCase):
    def setUp(self):
        cache.clear()
        professor = criar_professor(criar_academia())
        self.client.force_authenticate(professor.usuario)

    def test_consulta_pela_api(self):
        with respondendo(equipes("Alliance Jiu Jitsu")):
            resposta = self.client.get(
                "/api/v1/consulta/", {"tipo": "equipe", "termo": "alliance jiu jitsu"}
            )
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual([r["fonte"] for r in resposta.data], ["IBJJF", "CBJJ"])
        self.assertEqual(resposta.data[0]["situacao"], "valido")
        self.assertEqual(resposta.data[0]["rotulo"], "VÁLIDO")

    def test_parametros_invalidos_400(self):
        resposta = self.client.get("/api/v1/consulta/", {"tipo": "atleta", "termo": "ab"})
        self.assertEqual(resposta.status_code, 400)
        self.assertEqual(set(resposta.data), {"tipo", "termo"})

    def test_sem_token_401(self):
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/v1/consulta/").status_code, 401)
