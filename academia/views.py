from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, DeleteView, ListView, UpdateView
from django_tables2 import SingleTableMixin

from .acesso import ProfessorMixin, eh_professor, membro_do
from .forms import MembroForm
from .models import Faixa, Membro
from .servicos import presencas_na_faixa
from .tables import MembroTable


@login_required
def inicio(request):
    membro = membro_do(request.user)
    contexto = {}
    if membro:
        contexto["presencas"] = presencas_na_faixa(membro)
    if eh_professor(request.user):
        academia = membro.academia
        contexto["ativos"] = academia.membros.filter(ativo=True).count()
        contexto["entradas_hoje"] = (
            academia.membros.filter(
                entradas__liberada=True, entradas__momento__date=timezone.localdate()
            )
            .distinct()
            .count()
        )
    return render(request, "academia/inicio.html", contexto)


class DaAcademia(ProfessorMixin):
    """Restringe qualquer consulta à academia do professor: fora dela, 404."""

    model = Membro
    success_url = reverse_lazy("membro_lista")

    def get_queryset(self):
        return Membro.objects.filter(academia=self.membro.academia)


class MembroListView(DaAcademia, SingleTableMixin, ListView):
    table_class = MembroTable
    template_name = "academia/membro_lista.html"
    paginate_by = None
    table_pagination = {"per_page": 20}

    def get_queryset(self):
        membros = super().get_queryset()
        busca = self.request.GET.get("q", "").strip()
        faixa = self.request.GET.get("faixa", "")
        ativo = self.request.GET.get("ativo", "")
        if busca:
            membros = membros.filter(Q(nome__icontains=busca) | Q(usuario__username__iexact=busca))
        if faixa in Faixa.values:
            membros = membros.filter(faixa=faixa)
        if ativo in ("sim", "nao"):
            membros = membros.filter(ativo=ativo == "sim")
        return membros

    def get_context_data(self, **kwargs):
        return super().get_context_data(faixas=Faixa.choices, **kwargs)


class MembroCreateView(DaAcademia, CreateView):
    form_class = MembroForm
    template_name = "academia/membro_form.html"

    def form_valid(self, form):
        form.instance.academia = self.membro.academia
        return super().form_valid(form)


class MembroUpdateView(DaAcademia, UpdateView):
    form_class = MembroForm
    template_name = "academia/membro_form.html"


class MembroDeleteView(DaAcademia, DeleteView):
    template_name = "academia/membro_excluir.html"

    def get_queryset(self):
        # O professor não exclui o próprio cadastro: perderia o acesso.
        return super().get_queryset().exclude(pk=self.membro.pk)
