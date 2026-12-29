"""Dados fictícios para demonstrar o BJJHub em qualquer computador."""

import random
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from academia.acesso import GRUPO_ALUNO, GRUPO_PROFESSOR
from academia.models import Academia, Entrada, Membro, Pagamento, Treino, Turma
from academia.servicos import liberar_agenda
from ia import evasao
from ia.models import Amostra

# (nome, idade, faixa, dias desde o último treino, treinos por semana)
ALUNOS = [
    ("Ana Demonstração", 29, "azul", 1, 4),
    ("Bruno Exemplo", 34, "roxa", 2, 3),
    ("Carla Fictícia", 22, "branca", 40, 1),
    ("Diego Modelo", 41, "marrom", 3, 3),
    ("Elisa Teste", 19, "azul", 1, 5),
    ("Fábio Amostra", 27, "branca", 55, 1),
    ("Gabi Ensaio", 9, "cinza", 4, 2),
    ("Heitor Piloto", 13, "amarela", 2, 2),
    ("Íris Simulada", 37, "branca", 25, 1),
    ("João Protótipo", 24, "azul", 1, 4),
    ("Lara Inventada", 31, "roxa", 70, 1),
    ("Miguel Hipotético", 7, "branca", 6, 2),
]


# Plano de cada aluno, em dias a partir de hoje: -8 mostra o aviso e -20, o bloqueio.
PLANOS = {5: -20, 8: -8}
TURMAS = [("Adulto noite", (0, 1, 2, 3, 4), 19, 20), ("Kids", (1, 3), 17, 18)]


SENHA_PADRAO = "Demo!2026bjj"


def _exigir_senha_propria(senha):
    """Num servidor público, as contas de demonstração não podem usar a senha do README."""
    try:
        if senha == SENHA_PADRAO:
            raise ValidationError("Essa é a senha do README.")
        validate_password(senha, User(username="professor"))
    except ValidationError as erro:
        motivos = " ".join(erro.messages)
        raise CommandError(
            f"Fora do desenvolvimento, informe uma --senha forte. {motivos}"
        ) from erro


def _conta(login, grupo, senha):
    usuario, nova = User.objects.get_or_create(username=login)
    if nova:
        usuario.set_password(senha)
        usuario.save()
    usuario.groups.add(Group.objects.get(name=grupo))
    return usuario


def _historico(membro, ultimo, por_semana, sorteio):
    hoje = timezone.localdate()
    for atras in range(ultimo, 90):
        if atras != ultimo and sorteio.random() > por_semana / 7:
            continue
        momento = timezone.make_aware(datetime.combine(hoje - timedelta(days=atras), time(19, 0)))
        Entrada.objects.create(membro=membro, momento=momento, liberada=True, distancia_m=20)
        if sorteio.random() < 0.4:
            Treino.objects.create(
                membro=membro,
                data=hoje - timedelta(days=atras),
                tep=sorteio.randint(4, 9),
                ttp=sorteio.randint(5, 9),
                tdp=sorteio.randint(1, 4),
                notas=sorteio.choice(["", "Foco em passagem de guarda.", "Rolas intensos."]),
            )


class Command(BaseCommand):
    help = "Cria usuários, academia e dados fictícios e treina o modelo de demonstração."

    def add_arguments(self, parser):
        parser.add_argument("--senha", default=SENHA_PADRAO, help="Senha das contas criadas.")

    def handle(self, *args, senha, **options):
        if not settings.DEBUG:
            _exigir_senha_propria(senha)
        with transaction.atomic():
            self._popular(senha)
        if not Amostra.objects.exists():
            Amostra.objects.bulk_create([Amostra(**linha) for linha in evasao.gerar_dados()])
        evasao.treinar()
        if settings.MIDIA_DIR and settings.MIDIA_DIR.is_dir():
            call_command("importar_videos", stdout=self.stdout)
        mostrada = senha if settings.DEBUG else "a que você informou"
        self.stdout.write(
            f"Pronto. Contas: professor, aluno. Senha: {mostrada} (apenas em contas novas)."
        )

    def _popular(self, senha):
        academia, _ = Academia.objects.get_or_create(
            nome="Academia Demonstração",
            defaults={
                "cidade": "Goiânia",
                "latitude": -16.6869,
                "longitude": -49.2648,
                # Chave fictícia: o domínio .example não existe, então ninguém paga de verdade.
                "pix_chave": "pix@bjjhub.example",
                "pix_nome": "Academia Demonstracao",
                "pix_cidade": "Goiania",
            },
        )
        if academia.membros.exists():
            return
        sorteio = random.Random(42)
        hoje = timezone.localdate()
        for nome, dias, inicio, fim in TURMAS:
            for dia in dias:
                Turma.objects.create(
                    academia=academia, nome=nome, dia=dia, inicio=time(inicio), fim=time(fim)
                )
        liberar_agenda(academia, 7)
        Membro.objects.create(
            usuario=_conta("professor", GRUPO_PROFESSOR, senha),
            academia=academia,
            nome="Professor Demonstração",
            nascimento=date(hoje.year - 40, 3, 15),
            faixa="preta",
            matriculado_em=hoje - timedelta(days=3000),
        )
        for indice, (nome, idade, faixa, ultimo, por_semana) in enumerate(ALUNOS):
            membro = Membro.objects.create(
                usuario=_conta("aluno", GRUPO_ALUNO, senha) if indice == 0 else None,
                academia=academia,
                nome=nome,
                nascimento=date(hoje.year - idade, 1, 20),
                faixa=faixa,
                faixa_desde=hoje - timedelta(days=800),
                matriculado_em=hoje - timedelta(days=200 + 90 * indice),
                presencas_anteriores=sorteio.randint(0, 40),
                plano_valido_ate=hoje + timedelta(days=PLANOS.get(indice, 30)),
                responsavel_nome="Responsável Demonstração" if idade < 18 else "",
                responsavel_contato="(00) 00000-0000" if idade < 18 else "",
            )
            Pagamento.objects.create(
                membro=membro,
                data=membro.plano_valido_ate - timedelta(days=30),
                valor=150 if idade >= 16 else 120,
                forma=sorteio.choice(Pagamento.Forma.values),
                valido_ate=membro.plano_valido_ate,
            )
            _historico(membro, ultimo, por_semana, sorteio)
