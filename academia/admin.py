from datetime import date

from django.contrib import admin

from . import regras
from .models import (
    Academia,
    Aula,
    Conteudo,
    Entrada,
    Graduacao,
    Membro,
    Pagamento,
    RegistroExercicio,
    Reserva,
    Treino,
    Turma,
)


@admin.action(description="Ativar membros selecionados")
def ativar(modeladmin, request, queryset):
    queryset.update(ativo=True)


@admin.action(description="Inativar membros selecionados")
def inativar(modeladmin, request, queryset):
    queryset.update(ativo=False)


@admin.register(Membro)
class MembroAdmin(admin.ModelAdmin):
    list_display = ("nome", "academia", "faixa", "graus", "idade", "ativo", "plano_valido_ate")
    list_filter = ("academia", "faixa", "ativo")
    search_fields = ("nome",)
    ordering = ("academia", "nome")
    actions = [ativar, inativar]

    @admin.display(description="Idade")
    def idade(self, obj):
        return regras.idade_real(obj.nascimento, date.today())


@admin.register(Academia)
class AcademiaAdmin(admin.ModelAdmin):
    list_display = ("nome", "cidade", "situacao", "conferida_em")
    search_fields = ("nome", "cidade")


@admin.register(Entrada)
class EntradaAdmin(admin.ModelAdmin):
    list_display = ("momento", "membro", "liberada", "motivo", "distancia_m")
    list_filter = ("liberada", "membro__academia")


class ExercicioInline(admin.TabularInline):
    model = RegistroExercicio
    extra = 0


@admin.register(Treino)
class TreinoAdmin(admin.ModelAdmin):
    list_display = ("data", "membro", "tipo", "intensidade", "tep", "ttp", "tdp")
    list_filter = ("tipo", "intensidade")
    inlines = [ExercicioInline]


@admin.register(Conteudo)
class ConteudoAdmin(admin.ModelAdmin):
    list_display = ("titulo", "serie", "ordem", "credito")
    list_filter = ("serie",)
    search_fields = ("titulo",)


# Para corrigir um pagamento ou uma graduação lançados por engano.
admin.site.register([Pagamento, Graduacao, Turma, Aula, Reserva])
