from datetime import date

from django.contrib import admin

from .models import Academia, Conteudo, Entrada, Membro, RegistroExercicio, Treino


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
        hoje = date.today()
        n = obj.nascimento
        return hoje.year - n.year - ((hoje.month, hoje.day) < (n.month, n.day))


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
