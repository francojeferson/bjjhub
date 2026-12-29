from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.generic import TemplateView, View

from academia.acesso import ProfessorMixin
from academia.models import Membro
from academia.pix import codigo_da_academia, qr_pix

from . import ranking, servicos
from .fontes import validar
from .forms import ConsultaForm, RankingAtletaForm, RankingEquipeForm


@login_required
def consulta(request):
    form = ConsultaForm(request.GET or None)
    contexto = {"form": form}
    if form.is_valid():
        try:
            contexto["resultados"] = servicos.consultar_com_cota(request.user, **form.cleaned_data)
            contexto["momento"] = timezone.localtime()
        except ValueError as erro:
            form.add_error("termo", str(erro))
        except servicos.LimiteDeConsultas as erro:
            messages.error(request, str(erro))
    contexto["restantes"] = servicos.consultas_restantes(request.user)
    contexto["limite"] = servicos.limite_mensal(request.user)
    return render(request, "consulta/consulta.html", contexto)


@login_required
def rankings(request):
    qual = request.GET.get("o")
    atleta = RankingAtletaForm(request.GET if qual == "atleta" else None)
    equipe = RankingEquipeForm(request.GET if qual == "equipe" else None, prefix=None)
    contexto = {"atleta": atleta, "equipe": equipe}
    try:
        if qual == "atleta" and atleta.is_valid():
            servicos.gastar_consulta(request.user)
            contexto["resultado"] = ranking.consultar_atleta(**atleta.cleaned_data)
        elif qual == "equipe" and equipe.is_valid():
            servicos.gastar_consulta(request.user)
            contexto["resultado"] = ranking.consultar_equipe(equipe.cleaned_data["nome"])
    except servicos.LimiteDeConsultas as erro:
        messages.error(request, str(erro))
    contexto["restantes"] = servicos.consultas_restantes(request.user)
    contexto["limite"] = servicos.limite_mensal(request.user)
    return render(request, "consulta/ranking.html", contexto)


def _conferir(request, conferir, registro, tipo):
    """Uma conferência também é uma consulta: valida, conta na cota e grava."""
    try:
        validar(tipo, registro.nome)
        servicos.gastar_consulta(request.user)
    except (ValueError, servicos.LimiteDeConsultas) as erro:
        messages.error(request, str(erro))
        return
    if conferir(registro):
        messages.success(request, "Registro conferido.")
    else:
        messages.warning(request, "A fonte não respondeu. O registro anterior foi mantido.")


class AcademiaView(ProfessorMixin, TemplateView):
    template_name = "consulta/academia.html"

    def get_context_data(self, **kwargs):
        pix = codigo_da_academia(self.membro.academia)  # sem valor: é a conferência da chave
        return super().get_context_data(pix=pix, qr=qr_pix(pix) if pix else "", **kwargs)


class ConferirAcademiaView(ProfessorMixin, View):
    def post(self, request):
        _conferir(request, servicos.conferir_academia, self.membro.academia, "equipe")
        return redirect("academia")


class ConferirMembroView(ProfessorMixin, View):
    def post(self, request, pk):
        membro = get_object_or_404(Membro, pk=pk, academia=self.membro.academia, faixa="preta")
        _conferir(request, servicos.conferir_faixa_preta, membro, "faixa_preta")
        return redirect("membro_editar", pk=membro.pk)
