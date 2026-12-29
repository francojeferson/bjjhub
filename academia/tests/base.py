"""Fábricas de dados fictícios para os testes."""

from datetime import date

from django.contrib.auth.models import Group, User

from academia.acesso import GRUPO_ALUNO, GRUPO_PROFESSOR
from academia.models import Academia, Membro

SENHA = "Tatame!2026x"


def criar_academia(nome="Academia Alfa", **campos):
    return Academia.objects.create(nome=nome, **campos)


def criar_membro(academia, nome="Ana Teste", **campos):
    campos.setdefault("nascimento", date(1995, 5, 10))
    return Membro.objects.create(academia=academia, nome=nome, **campos)


def criar_usuario(login, grupo=None):
    usuario = User.objects.create_user(username=login, password=SENHA)
    if grupo:
        usuario.groups.add(Group.objects.get(name=grupo))
    return usuario


def criar_professor(academia, login="prof", **campos):
    campos.setdefault("faixa", "preta")
    return criar_membro(
        academia, nome=f"Professor {login}", usuario=criar_usuario(login, GRUPO_PROFESSOR), **campos
    )


def criar_aluno(academia, login="aluno", **campos):
    campos.setdefault("nome", f"Aluno {login}")
    return criar_membro(academia, usuario=criar_usuario(login, GRUPO_ALUNO), **campos)
