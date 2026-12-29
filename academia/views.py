from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, DeleteView, ListView, UpdateView, View
from django_tables2 import SingleTableMixin

from .acesso import MembroMixin, ProfessorMixin, eh_professor, membro_do
from .forms import ArquivoForm, CheckinForm, LocalForm, MembroForm
from .models import Entrada, Faixa, Membro
from .servicos import (
    exportar_presencas,
    importar_membros,
    presencas_na_faixa,
    registrar_checkin,
)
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


class CheckinView(MembroMixin, View):
    def get(self, request):
        return render(request, "academia/checkin.html", {"form": CheckinForm()})

    def post(self, request):
        form = CheckinForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                entrada = registrar_checkin(self.membro, **form.cleaned_data)
            except ValueError as erro:
                form.add_error("foto", str(erro))
            else:
                return redirect("checkin_resultado", pk=entrada.pk)
        return render(request, "academia/checkin.html", {"form": form})


class CheckinResultadoView(MembroMixin, View):
    def get(self, request, pk):
        entrada = get_object_or_404(Entrada, pk=pk, membro=self.membro)
        contexto = {"entrada": entrada, "presencas": presencas_na_faixa(self.membro)}
        return render(request, "academia/checkin_resultado.html", contexto)


class FotoView(MembroMixin, View):
    """A foto só sai por aqui: para o próprio aluno e o professor da academia dele."""

    def get(self, request, pk):
        entradas = Entrada.objects.filter(membro=self.membro)
        if eh_professor(request.user):
            entradas = Entrada.objects.filter(membro__academia=self.membro.academia)
        entrada = get_object_or_404(entradas, pk=pk)
        if not entrada.foto:
            raise Http404
        return FileResponse(entrada.foto.open("rb"), content_type="image/jpeg")


def _data(texto, padrao):
    try:
        return date.fromisoformat(texto or "")
    except ValueError:
        return padrao


class EntradasView(ProfessorMixin, View):
    def get(self, request):
        dia = _data(request.GET.get("data"), timezone.localdate())
        entradas = Entrada.objects.filter(
            membro__academia=self.membro.academia, momento__date=dia
        ).select_related("membro")
        contexto = {
            "dia": dia,
            "inicio_mes": dia.replace(day=1),
            "entradas": entradas,
            "membros": self.membro.academia.membros.filter(ativo=True),
        }
        return render(request, "academia/entradas.html", contexto)


class LancarEntradaView(ProfessorMixin, View):
    def post(self, request):
        escolhido = request.POST.get("membro", "")
        membros = self.membro.academia.membros.all()
        membro = membros.filter(pk=escolhido).first() if escolhido.isdigit() else None
        if membro is None:
            messages.error(request, "Escolha um membro da sua academia.")
        else:
            Entrada.objects.create(
                membro=membro,
                liberada=True,
                motivo="Lançada pelo professor.",
                lancada_por=request.user,
            )
            messages.success(request, f"Entrada de {membro.nome} lançada.")
        return redirect("entradas")


class PresencasCsvView(ProfessorMixin, View):
    def get(self, request):
        hoje = timezone.localdate()
        fim = _data(request.GET.get("fim"), hoje)
        inicio = _data(request.GET.get("inicio"), fim - timedelta(days=30))
        texto = exportar_presencas(self.membro.academia, inicio, fim)
        resposta = HttpResponse(texto.encode("utf-8"), content_type="text/csv; charset=utf-8")
        resposta["Content-Disposition"] = 'attachment; filename="presencas.csv"'
        return resposta


class ImportarMembrosView(ProfessorMixin, View):
    def get(self, request):
        return render(request, "academia/importar.html", {"form": ArquivoForm()})

    def post(self, request):
        form = ArquivoForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                total = importar_membros(form.cleaned_data["arquivo"], self.membro.academia)
            except ValueError as erro:
                form.add_error("arquivo", str(erro))
            else:
                messages.success(request, f"{total} membros importados.")
                return redirect("membro_lista")
        return render(request, "academia/importar.html", {"form": form})


class LocalView(ProfessorMixin, View):
    def post(self, request):
        form = LocalForm(request.POST, instance=self.membro.academia)
        if form.is_valid():
            form.save()
            messages.success(request, "Localização da academia gravada.")
        else:
            messages.error(
                request,
                "Não foi possível gravar. Permita a localização e use um raio de 30 a 2000.",
            )
        return redirect("academia")
