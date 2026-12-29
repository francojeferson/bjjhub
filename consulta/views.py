from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.generic import TemplateView, View

from academia.acesso import ProfessorMixin
from academia.models import Membro

from . import servicos
from .fontes import consultar
from .forms import ConsultaForm


@login_required
def consulta(request):
    form = ConsultaForm(request.GET or None)
    contexto = {"form": form}
    if form.is_valid():
        try:
            contexto["resultados"] = consultar(**form.cleaned_data)
            contexto["momento"] = timezone.localtime()
        except ValueError as erro:
            form.add_error("termo", str(erro))
    return render(request, "consulta/consulta.html", contexto)


def _avisar(request, gravou):
    if gravou:
        messages.success(request, "Registro conferido.")
    else:
        messages.warning(request, "A fonte não respondeu. O registro anterior foi mantido.")


class AcademiaView(ProfessorMixin, TemplateView):
    template_name = "consulta/academia.html"


class ConferirAcademiaView(ProfessorMixin, View):
    def post(self, request):
        _avisar(request, servicos.conferir_academia(self.membro.academia))
        return redirect("academia")


class ConferirMembroView(ProfessorMixin, View):
    def post(self, request, pk):
        membro = get_object_or_404(Membro, pk=pk, academia=self.membro.academia, faixa="preta")
        _avisar(request, servicos.conferir_faixa_preta(membro))
        return redirect("membro_editar", pk=membro.pk)
