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

from ia.llm import ErroIA, extrair_treino

from . import graficos, regras, videos
from .acesso import MembroMixin, ProfessorMixin, eh_professor, membro_do
from .forms import (
    ArquivoForm,
    CheckinForm,
    LocalForm,
    MembroForm,
    TreinoForm,
    exercicios_da_planilha,
)
from .models import Conteudo, Entrada, Faixa, Membro, Treino
from .servicos import (
    dias_com_entrada,
    elegibilidade_do_membro,
    exportar_presencas,
    importar_fc,
    importar_membros,
    presencas_na_faixa,
    presencas_por_mes,
    registrar_checkin,
    sessoes_intensas,
    taxas,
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
        contexto["elegiveis"] = sum(
            elegibilidade_do_membro(m).elegivel for m in academia.membros.filter(ativo=True)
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
        contexto = {"entrada": entrada, "situacao": elegibilidade_do_membro(self.membro)}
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
    """Data vinda da URL, sempre entre 2000 e hoje: nos extremos, o fuso estoura."""
    try:
        dia = date.fromisoformat(texto or "")
    except ValueError:
        return padrao
    return min(max(dia, date(2000, 1, 1)), timezone.localdate())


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
        numerico = escolhido.isascii() and escolhido.isdigit()
        membro = membros.filter(pk=escolhido).first() if numerico else None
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


class DoDiario(MembroMixin, View):
    """Aluno: só o próprio diário. Professor: o de qualquer membro da academia. Fora disso, 404."""

    def membros_visiveis(self):
        if eh_professor(self.request.user):
            return Membro.objects.filter(academia=self.membro.academia)
        return Membro.objects.filter(pk=self.membro.pk)

    def dono(self, pk):
        return self.membro if pk is None else get_object_or_404(self.membros_visiveis(), pk=pk)

    def treino(self, pk):
        return get_object_or_404(Treino.objects.filter(membro__in=self.membros_visiveis()), pk=pk)


class DiarioView(DoDiario):
    def get(self, request, pk=None):
        dono = self.dono(pk)
        treinos = list(dono.treinos.all()[:50])
        for treino in treinos:
            treino.tep_tela, treino.ttp_tela, treino.tdp_tela = taxas(treino)
        hoje = timezone.localdate()
        contexto = {
            "dono": dono,
            "de_outro": dono.pk != self.membro.pk,
            "treinos": treinos,
            "presencas_mes": dias_com_entrada(dono, hoje.replace(day=1)),
            "situacao": elegibilidade_do_membro(dono, hoje),
            "proxima_faixa": _rotulo(elegibilidade_do_membro(dono, hoje).proxima),
            "progredir": regras.sugerir_progressao(sessoes_intensas(dono)),
            "grafico": graficos.presencas(presencas_por_mes(dono)),
        }
        return render(request, "academia/diario.html", contexto)


class NovoTreinoView(DoDiario):
    def mostrar(self, request, dono, form, exercicios, relato=""):
        contexto = {"dono": dono, "form": form, "exercicios": exercicios, "relato": relato}
        return render(request, "academia/treino_form.html", contexto)

    def get(self, request, pk=None):
        return self.mostrar(request, self.dono(pk), TreinoForm(), exercicios_da_planilha())

    def post(self, request, pk=None):
        dono = self.dono(pk)
        if request.POST.get("acao") == "preencher":
            return self.preencher(request, dono)
        form = TreinoForm(request.POST, instance=Treino(membro=dono, autor=request.user))
        exercicios = exercicios_da_planilha(request.POST)
        valido = form.is_valid() and exercicios.is_valid()
        preencheu = any(linha.has_changed() for linha in exercicios.forms)
        if valido and preencheu and form.cleaned_data["tipo"] != Treino.Tipo.CONDICIONAMENTO:
            form.add_error(
                "tipo", "Há exercícios preenchidos: escolha Condicionamento ou limpe a tabela."
            )
            valido = False
        if not valido:
            return self.mostrar(request, dono, form, exercicios)
        treino = form.save()
        if treino.tipo == Treino.Tipo.CONDICIONAMENTO:
            exercicios.instance = treino
            exercicios.save()
        messages.success(request, "Treino registrado.")
        return redirect("treino", pk=treino.pk)

    def preencher(self, request, dono):
        """A IA sugere os campos. Nada é gravado até o usuário salvar."""
        relato = request.POST.get("relato", "").strip()[:500]
        iniciais = {"notas": relato}
        if not relato:
            messages.error(request, "Escreva como foi o treino.")
        else:
            try:
                sugestao = extrair_treino(relato)
                iniciais.update({c: v for c, v in sugestao.items() if v not in (None, "")})
            except ErroIA as erro:
                messages.error(request, str(erro))
        form = TreinoForm(initial=iniciais)
        return self.mostrar(request, dono, form, exercicios_da_planilha(), relato)


class TreinoView(DoDiario):
    def get(self, request, pk):
        treino = self.treino(pk)
        treino.tep_tela, treino.ttp_tela, treino.tdp_tela = taxas(treino)
        contexto = {"treino": treino, "form": ArquivoForm()}
        amostras = list(treino.amostras_fc.values_list("bpm", flat=True))
        if amostras:
            idade = treino.data.year - treino.membro.nascimento.year
            contexto["grafico"] = graficos.frequencia_cardiaca(amostras, regras.fc_maxima(idade))
        return render(request, "academia/treino.html", contexto)


class ImportarFcView(DoDiario):
    def post(self, request, pk):
        treino = self.treino(pk)
        form = ArquivoForm(request.POST, request.FILES)
        if not form.is_valid():
            messages.error(request, "Escolha um arquivo de texto de até 1 MB.")
        else:
            try:
                total = importar_fc(treino, form.cleaned_data["arquivo"])
            except ValueError as erro:
                messages.error(request, str(erro))
            else:
                messages.success(request, f"{total} medições importadas.")
        return redirect("treino", pk=treino.pk)


def _rotulo(faixa):
    return Faixa(faixa).label if faixa else ""


class GraduacaoView(ProfessorMixin, View):
    def get(self, request):
        hoje = timezone.localdate()
        linhas = []
        for membro in self.membro.academia.membros.filter(ativo=True):
            situacao = elegibilidade_do_membro(membro, hoje)
            if situacao.proxima:
                linhas.append((membro, situacao, _rotulo(situacao.proxima)))
        linhas.sort(key=lambda linha: (not linha[1].elegivel, linha[0].nome))
        return render(request, "academia/graduacao.html", {"linhas": linhas})


@login_required
def lista_de_videos(request):
    itens = [
        (conteudo, videos.caminho_do_video(conteudo) is not None)
        for conteudo in Conteudo.objects.all()
    ]
    return render(request, "academia/videos.html", {"itens": itens})


@login_required
def arquivo_de_video(request, pk):
    caminho = videos.caminho_do_video(get_object_or_404(Conteudo, pk=pk))
    if caminho is None:
        raise Http404
    return videos.responder(request, caminho)
