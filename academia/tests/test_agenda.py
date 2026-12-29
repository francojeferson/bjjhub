"""Reserva de aulas: o professor libera a agenda e o aluno reserva a presença."""

from datetime import time, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from academia.models import Aula, Entrada, Reserva, Turma

from .base import criar_academia, criar_aluno, criar_professor


def hoje():
    return timezone.localdate()


class AgendaBase(TestCase):
    def setUp(self):
        self.academia = criar_academia()
        self.professor = criar_professor(self.academia)
        self.ana = criar_aluno(self.academia, login="ana", nome="Ana Reserva")
        self.bia = criar_aluno(self.academia, login="bia", nome="Bia Espera")

    def turma(self, dias=1, vagas=20, inicio=time(19), academia=None):
        dia = (hoje() + timedelta(days=dias)).weekday()
        return Turma.objects.create(
            academia=academia or self.academia,
            nome="Noite",
            dia=dia,
            inicio=inicio,
            fim=time(23, 59),
            vagas=vagas,
        )

    def aula(self, dias=1, **turma):
        t = self.turma(dias=dias, **turma)
        return Aula.objects.create(turma=t, data=hoje() + timedelta(days=dias), vagas=t.vagas)

    def reservar(self, membro, aula):
        self.client.force_login(membro.usuario)
        return self.client.post(reverse("reserva", args=[aula.pk]), follow=True)

    def cancelar(self, membro, aula):
        self.client.force_login(membro.usuario)
        return self.client.post(reverse("reserva_cancelar", args=[aula.pk]), follow=True)

    def agenda(self, membro):
        self.client.force_login(membro.usuario)
        return self.client.get(reverse("agenda"))


class LiberarAgendaTest(AgendaBase):
    def liberar(self, membro, dias):
        self.client.force_login(membro.usuario)
        return self.client.post(reverse("agenda_liberar"), {"dias": dias}, follow=True)

    def test_cria_uma_aula_por_turma_no_dia_certo_sem_duplicar(self):
        turma = self.turma(dias=2, vagas=12)
        self.turma(dias=2, academia=criar_academia("Beta"))
        for _ in range(2):
            self.liberar(self.professor, 14)
        datas = list(Aula.objects.values_list("turma", "data", "vagas"))
        esperado = [(turma.pk, hoje() + timedelta(days=d), 12) for d in (2, 9)]
        self.assertEqual(datas, esperado)

    def test_so_o_professor_libera_e_o_prazo_tem_limite(self):
        self.turma()
        self.assertEqual(self.liberar(self.ana, 7).status_code, 403)
        for dias in (0, 61, "x"):
            self.liberar(self.professor, dias)
        self.assertFalse(Aula.objects.exists())


class ReservaTest(AgendaBase):
    def test_sem_vaga_entra_na_fila_e_sobe_quando_alguem_cancela(self):
        aula = self.aula(vagas=1)
        self.assertContains(self.reservar(self.ana, aula), "Vaga reservada")
        self.assertContains(self.reservar(self.bia, aula), "fila de espera")
        self.assertContains(self.agenda(self.bia), "Fila de espera: 1º")
        self.cancelar(self.ana, aula)
        self.assertContains(self.agenda(self.bia), "Reservado")

    def test_reservar_duas_vezes_conta_uma(self):
        aula = self.aula()
        self.reservar(self.ana, aula)
        self.reservar(self.ana, aula)
        self.assertEqual(Reserva.objects.count(), 1)

    def test_inadimplente_e_trancado_nao_reservam(self):
        aula = self.aula()
        for campos in (
            {"plano_valido_ate": hoje() - timedelta(days=15)},
            {"plano_valido_ate": None, "trancado_desde": hoje()},
        ):
            with self.subTest(campos):
                for campo, valor in campos.items():
                    setattr(self.ana, campo, valor)
                self.ana.save()
                self.assertContains(self.reservar(self.ana, aula), "Reserva bloqueada")
        self.assertFalse(Reserva.objects.exists())
        self.ana.plano_valido_ate, self.ana.trancado_desde = hoje() - timedelta(days=14), None
        self.ana.save()
        self.reservar(self.ana, aula)
        self.assertEqual(Reserva.objects.count(), 1)

    def test_aula_iniciada_cancelada_ou_de_outra_academia(self):
        iniciada = self.aula(dias=0, inicio=time(0))
        self.assertContains(self.reservar(self.ana, iniciada), "já começou")
        cancelada = self.aula()
        cancelada.cancelada = True
        cancelada.save()
        self.assertContains(self.reservar(self.ana, cancelada), "cancelada")
        fora = self.aula(academia=criar_academia("Beta"))
        self.assertEqual(self.reservar(self.ana, fora).status_code, 404)
        self.assertFalse(Reserva.objects.exists())

    def test_professor_cancela_a_aula_e_liberar_de_novo_nao_a_revive(self):
        aula = self.aula()
        url = reverse("aula_cancelar", args=[aula.pk])
        self.client.force_login(self.ana.usuario)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.professor.usuario)
        self.client.post(url)
        self.client.post(reverse("agenda_liberar"), {"dias": 7})
        self.assertEqual(list(Aula.objects.values_list("cancelada", flat=True)), [True])
        self.assertContains(self.agenda(self.ana), "Cancelada")

    def test_so_o_professor_ve_nomes_e_quem_esta_presente(self):
        aula = self.aula(dias=0, inicio=time(23, 59))
        self.reservar(self.ana, aula)
        self.reservar(self.bia, aula)
        Entrada.objects.create(membro=self.ana, liberada=True)
        self.assertNotContains(self.agenda(self.bia), "Ana Reserva")
        tela = self.agenda(self.professor)
        self.assertContains(tela, "Ana Reserva · presente")
        self.assertContains(tela, "Bia Espera")
        self.assertNotContains(tela, "Bia Espera · presente")
