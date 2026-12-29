import csv

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.generic import TemplateView, View
from django_tables2 import SingleTableView, tables

from academia.acesso import ProfessorMixin
from academia.models import Membro

from . import evasao, servicos
from .forms import ImportarForm, InferenciaForm
from .llm import ErroIA
from .models import Amostra


class InicioView(ProfessorMixin, TemplateView):
    template_name = "ia/inicio.html"

    def get_context_data(self, **kwargs):
        try:
            metricas = evasao.carregar()["metricas"]
        except evasao.ModeloNaoTreinado:
            metricas = None
        return super().get_context_data(
            amostras=Amostra.objects.count(), metricas=metricas, form=ImportarForm(), **kwargs
        )


class ExemploCsvView(ProfessorMixin, View):
    def get(self, request):
        resposta = HttpResponse(content_type="text/csv; charset=utf-8")
        resposta["Content-Disposition"] = 'attachment; filename="evasao_exemplo.csv"'
        escritor = csv.DictWriter(resposta, fieldnames=[*evasao.CAMPOS, "evadiu"], delimiter=";")
        escritor.writeheader()
        for linha in evasao.gerar_dados():
            escritor.writerow({**linha, "evadiu": int(linha["evadiu"])})
        return resposta


class ImportarView(ProfessorMixin, View):
    def post(self, request):
        form = ImportarForm(request.POST, request.FILES)
        if not form.is_valid():
            messages.error(request, "Escolha um arquivo CSV de até 1 MB.")
            return redirect("ia_inicio")
        try:
            total = evasao.importar_csv(form.cleaned_data["arquivo"])
        except ValueError as erro:
            messages.error(request, str(erro))
        else:
            messages.success(request, f"{total} linhas importadas.")
        return redirect("ia_inicio")


class TreinarView(ProfessorMixin, View):
    def post(self, request):
        try:
            evasao.treinar()
        except ValueError as erro:
            messages.error(request, str(erro))
        else:
            messages.success(request, "Modelo treinado.")
        return redirect("ia_inicio")


class AmostraTable(tables.Table):
    class Meta:
        model = Amostra
        fields = [*evasao.CAMPOS, "evadiu"]


class AmostrasView(ProfessorMixin, SingleTableView):
    model = Amostra
    table_class = AmostraTable
    template_name = "ia/amostras.html"


class ComModelo(ProfessorMixin, TemplateView):
    """Telas que precisam do modelo: sem ele, mostram um aviso no lugar de um erro."""

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        try:
            contexto.update(self.dados())
        except evasao.ModeloNaoTreinado as erro:
            contexto["sem_modelo"] = str(erro)
        return contexto


class MatrizView(ComModelo):
    template_name = "ia/matriz.html"

    def dados(self):
        matriz = evasao.avaliar()["matriz"]
        return {"linhas": zip(["Ficou", "Evadiu"], matriz, strict=True)}


def _curva(x, y, titulo, eixo_x, eixo_y, acaso):
    import plotly.graph_objects as go

    figura = go.Figure()
    figura.add_trace(go.Scatter(x=x, y=y, mode="lines", name="Modelo"))
    figura.add_trace(
        go.Scatter(x=[0, 1], y=acaso, mode="lines", name="Acaso", line={"dash": "dash"})
    )
    figura.update_layout(title=titulo, xaxis_title=eixo_x, yaxis_title=eixo_y)
    return figura.to_html(full_html=False, include_plotlyjs="cdn")


class RocView(ComModelo):
    template_name = "ia/grafico.html"

    def dados(self):
        a = evasao.avaliar()
        titulo = f"Curva ROC (área {a['auc_roc']:.2f})"
        return {
            "grafico": _curva(
                a["fpr"], a["tpr"], titulo, "Falsos positivos", "Verdadeiros positivos", [0, 1]
            )
        }


class PrView(ComModelo):
    template_name = "ia/grafico.html"

    def dados(self):
        a = evasao.avaliar()
        titulo = f"Curva Precision-Recall (área {a['auc_pr']:.2f})"
        acaso = [a["base_positivos"]] * 2
        return {
            "grafico": _curva(a["revocacao"], a["precisao"], titulo, "Revocação", "Precisão", acaso)
        }


class RiscoView(ComModelo):
    template_name = "ia/risco.html"

    def dados(self):
        return {"linhas": servicos.risco_dos_membros(self.membro.academia, timezone.localdate())}


class InferenciaView(ProfessorMixin, View):
    def get(self, request):
        return render(request, "ia/inferencia.html", {"form": InferenciaForm()})

    def post(self, request):
        form = InferenciaForm(request.POST)
        contexto = {"form": form}
        if form.is_valid():
            try:
                classe, probabilidade = evasao.prever(form.cleaned_data)
            except evasao.ModeloNaoTreinado as erro:
                contexto["sem_modelo"] = str(erro)
            else:
                contexto.update(classe=classe, percentual=round(probabilidade * 100))
        return render(request, "ia/inferencia.html", contexto)


class ResumoView(ProfessorMixin, View):
    def post(self, request, pk):
        membro = get_object_or_404(Membro, pk=pk, academia=self.membro.academia)
        contexto = {"membro": membro}
        try:
            if not servicos.dentro_do_limite(request):
                raise ErroIA(servicos.LIMITE_DA_IA, 429)
            contexto.update(servicos.resumo_do_membro(membro, timezone.localdate()))
        except ErroIA as erro:
            contexto["erro"] = str(erro)
        return render(request, "ia/resumo.html", contexto)
