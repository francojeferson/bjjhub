from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import OuterRef, Q, Subquery, Sum
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, DeleteView, ListView, UpdateView, View
from django_tables2 import SingleTableMixin

from ia.llm import ErroIA, extrair_treino
from ia.servicos import LIMITE_DA_IA, dentro_do_limite

from . import graficos, regras, videos
from .acesso import MembroMixin, ProfessorMixin, eh_professor, membro_do
from .forms import (
    ArquivoForm,
    CheckinForm,
    LocalForm,
    MembroForm,
    PagamentoForm,
    PixForm,
    TreinoForm,
    TurmaForm,
    exercicios_da_planilha,
)
from .models import Aula, Conteudo, Entrada, Faixa, Membro, Pagamento, Reserva, Treino, Turma
from .pix import codigo_da_academia, qr_pix
from .servicos import (
    DIAS_MAXIMOS_DA_AGENDA,
    ReservaBloqueada,
    alternar_trancamento,
    dias_com_entrada,
    elegibilidade_do_membro,
    exportar_presencas,
    importar_chamada,
    importar_membros,
    lancar_entrada,
    liberar_agenda,
    presencas_na_faixa,
    presencas_por_mes,
    registrar_checkin,
    registrar_pagamento,
    reservar,
    sessoes_intensas,
    taxas,
    turmas_de_hoje,
)
from .tables import MembroTable

RECADO_MENOR = "Peça ao seu responsável para falar com a academia."


def _para_o_aluno(membro, texto):
    """O menor não vê a cobrança: o assunto é com o responsável."""
    return RECADO_MENOR if membro.menor and texto.startswith("Mensalidade") else texto


def _aviso(membro):
    if membro.trancado_desde:
        return ""
    texto = regras.aviso_de_atraso(membro.plano_valido_ate, timezone.localdate())
    return _para_o_aluno(membro, texto)


@login_required
def inicio(request):
    membro = membro_do(request.user)
    contexto = {}
    if membro:
        contexto["presencas"] = presencas_na_faixa(membro)
        contexto["aviso"] = _aviso(membro)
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
    def mostrar(self, request, form):
        contexto = {"form": form, "turmas": turmas_de_hoje(self.membro.academia)}
        return render(request, "academia/checkin.html", contexto)

    def get(self, request):
        return self.mostrar(request, CheckinForm())

    def post(self, request):
        form = CheckinForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                entrada = registrar_checkin(self.membro, **form.cleaned_data)
            except ValueError as erro:
                form.add_error("foto", str(erro))
            else:
                return redirect("checkin_resultado", pk=entrada.pk)
        return self.mostrar(request, form)


class CheckinResultadoView(MembroMixin, View):
    def get(self, request, pk):
        entrada = get_object_or_404(Entrada, pk=pk, membro=self.membro)
        contexto = {
            "entrada": entrada,
            "situacao": elegibilidade_do_membro(self.membro),
            "motivo": _para_o_aluno(self.membro, entrada.motivo),
            "aviso": _aviso(self.membro) if entrada.liberada else "",
        }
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
        ).select_related("membro", "turma")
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
            entrada = lancar_entrada(membro, request.user)
            if entrada.liberada:
                messages.success(request, f"Entrada de {membro.nome} lançada.")
            else:
                messages.error(request, f"{membro.nome} está bloqueado. {entrada.motivo}")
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
            "graduacoes": dono.graduacoes.all(),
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
        elif not dentro_do_limite(request):
            messages.error(request, LIMITE_DA_IA)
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
        return render(request, "academia/treino.html", {"treino": treino})


def _rotulo(faixa):
    return Faixa(faixa).label if faixa else ""


class GraduacaoView(ProfessorMixin, View):
    def get(self, request):
        hoje = timezone.localdate()
        linhas = []
        for membro in self.membro.academia.membros.filter(ativo=True):
            situacao = elegibilidade_do_membro(membro, hoje)
            idade = hoje.year - membro.nascimento.year  # fórmula da IBJJF
            grau = regras.proximo_grau(membro.faixa, idade, membro.graus, situacao.presencas)
            if situacao.elegivel and situacao.meta:  # já pode trocar de faixa: o grau não importa
                grau = None
            if situacao.proxima or grau:
                linhas.append((membro, situacao, _rotulo(situacao.proxima), grau))
        linhas.sort(key=lambda linha: (not (linha[1].elegivel or linha[3]), linha[0].nome))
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


class CobrancaView(ProfessorMixin, View):
    def get(self, request):
        hoje = timezone.localdate()
        ultimo = Pagamento.objects.filter(membro=OuterRef("pk")).values("valor")[:1]
        membros = self.membro.academia.membros.filter(ativo=True).annotate(valor=Subquery(ultimo))
        linhas = [
            (m, *regras.situacao_da_mensalidade(m.trancado_desde, m.plano_valido_ate, hoje))
            for m in membros
        ]
        recebido = Pagamento.objects.filter(
            membro__academia=self.membro.academia, data__gte=hoje.replace(day=1)
        ).aggregate(total=Sum("valor"))["total"]
        contexto = {
            "linhas": linhas,
            "atrasados": sum(cor in ("warning", "danger") for _, _, cor in linhas),
            "recebido": recebido or 0,
            "formas": Pagamento.Forma.choices,
        }
        return render(request, "academia/cobranca.html", contexto)


class PagamentoView(ProfessorMixin, View):
    def post(self, request, pk):
        membro = get_object_or_404(Membro, pk=pk, academia=self.membro.academia)
        form = PagamentoForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Informe um valor de zero ou mais e de 1 a 12 meses.")
        else:
            try:
                pagamento = registrar_pagamento(membro, request.user, **form.cleaned_data)
            except ValueError as erro:
                messages.error(request, str(erro))
            else:
                ate = f"{pagamento.valido_ate:%d/%m/%Y}"
                messages.success(request, f"{membro.nome}: recebido. Plano válido até {ate}.")
        return redirect("cobranca")


class TrancamentoView(ProfessorMixin, View):
    def post(self, request, pk):
        membro = get_object_or_404(Membro, pk=pk, academia=self.membro.academia)
        # A tela diz o que quer: um clique duplo não desfaz o primeiro.
        if bool(membro.trancado_desde) == (request.POST.get("acao") == "destrancar"):
            alternar_trancamento(membro)
        estado = "trancada" if membro.trancado_desde else "destrancada"
        messages.success(request, f"Matrícula de {membro.nome} {estado}.")
        return redirect("cobranca")


def _pix_do_membro(membro):
    """O código para pagar 1 mês, ou "". Só para quem é cobrado."""
    if not membro.plano_valido_ate or membro.trancado_desde or membro.menor:
        return ""
    ultimo = membro.pagamentos.first()
    valor = ultimo.valor / ultimo.meses if ultimo else None
    return codigo_da_academia(membro.academia, valor)


class MensalidadeView(MembroMixin, View):
    """A própria mensalidade: situação e histórico."""

    def get(self, request):
        membro = self.membro
        rotulo, cor = regras.situacao_da_mensalidade(
            membro.trancado_desde, membro.plano_valido_ate, timezone.localdate()
        )
        pix = _pix_do_membro(membro)
        contexto = {
            "rotulo": rotulo,
            "cor": cor,
            "menor": membro.menor,
            "pagamentos": membro.pagamentos.all(),
            "recado": RECADO_MENOR,
            "pix": pix,
            "qr": qr_pix(pix) if pix else "",
        }
        return render(request, "academia/mensalidade.html", contexto)


class TurmasView(MembroMixin, View):
    """Todos veem os horários. Só o professor cria."""

    def mostrar(self, request, form):
        contexto = {"turmas": self.membro.academia.turmas.all(), "form": form}
        return render(request, "academia/turmas.html", contexto)

    def get(self, request):
        return self.mostrar(request, TurmaForm())

    def post(self, request):
        if not eh_professor(request.user):
            raise PermissionDenied("Só o professor cria turmas.")
        form = TurmaForm(request.POST, instance=Turma(academia=self.membro.academia))
        if not form.is_valid():
            return self.mostrar(request, form)
        form.save()
        messages.success(request, "Turma criada.")
        return redirect("turmas")


class ExcluirTurmaView(ProfessorMixin, View):
    def post(self, request, pk):
        get_object_or_404(Turma, pk=pk, academia=self.membro.academia).delete()
        messages.success(request, "Turma excluída.")
        return redirect("turmas")


class PixView(ProfessorMixin, View):
    def post(self, request):
        form = PixForm(request.POST, instance=self.membro.academia)
        if form.is_valid():
            form.save()
            messages.success(request, "Pix da academia gravado.")
        else:
            messages.error(request, " ".join(e for erros in form.errors.values() for e in erros))
        return redirect("academia")


class ChamadaView(ProfessorMixin, View):
    def post(self, request):
        form = ArquivoForm(request.POST, request.FILES)
        if not form.is_valid():
            messages.error(request, "Escolha um arquivo de texto de até 1 MB.")
            return redirect("entradas")
        try:
            presencas, bloqueios = importar_chamada(
                form.cleaned_data["arquivo"], self.membro.academia, request.user
            )
        except ValueError as erro:
            messages.error(request, str(erro))
        else:
            messages.success(
                request,
                f"Chamada importada: {presencas} presença{'s' if presencas != 1 else ''} "
                f"e {bloqueios} bloqueio{'s' if bloqueios != 1 else ''}.",
            )
        return redirect("entradas")


def _linha_da_agenda(aula, membro, presentes, professor):
    reservas = list(aula.reservas.all())
    ids = [reserva.membro_id for reserva in reservas]
    posicao = ids.index(membro.pk) + 1 if membro.pk in ids else 0
    nomes = [
        (r.membro.nome, (r.membro_id, aula.data) in presentes, indice > aula.vagas)
        for indice, r in enumerate(reservas, start=1)
    ]
    return {
        "aula": aula,
        "ocupadas": min(len(reservas), aula.vagas),
        "fila": max(len(reservas) - aula.vagas, 0),
        "posicao": posicao,
        "espera": max(posicao - aula.vagas, 0),
        "aberta": not aula.cancelada and not aula.comecou,
        "nomes": nomes if professor else [],
    }


class AgendaView(MembroMixin, View):
    def get(self, request):
        academia = self.membro.academia
        hoje = timezone.localdate()
        professor = eh_professor(request.user)
        aulas = (
            Aula.objects.filter(turma__academia=academia, data__gte=hoje)
            .select_related("turma")
            .prefetch_related("reservas__membro")
        )
        presentes = set()
        if professor:  # presença é a entrada liberada no dia da aula
            entradas = Entrada.objects.filter(
                membro__academia=academia, liberada=True, momento__date__gte=hoje
            ).values_list("membro_id", "momento")
            presentes = {(pk, timezone.localdate(momento)) for pk, momento in entradas}
        linhas = [_linha_da_agenda(a, self.membro, presentes, professor) for a in aulas]
        contexto = {"linhas": linhas, "maximo": DIAS_MAXIMOS_DA_AGENDA}
        return render(request, "academia/agenda.html", contexto)


class DaAgenda(MembroMixin, View):
    def aula(self, pk):
        aulas = Aula.objects.filter(turma__academia=self.membro.academia).select_related("turma")
        return get_object_or_404(aulas, pk=pk)


class ReservaView(DaAgenda):
    def post(self, request, pk):
        aula = self.aula(pk)
        try:
            posicao = reservar(aula, self.membro)
        except ReservaBloqueada as erro:
            motivo = _para_o_aluno(self.membro, str(erro))
            messages.error(request, f"Reserva bloqueada. {motivo}")
        except ValueError as erro:
            messages.error(request, str(erro))
        else:
            if posicao > aula.vagas:
                lugar = posicao - aula.vagas
                messages.warning(request, f"Aula cheia: você é o {lugar}º na fila de espera.")
            else:
                messages.success(request, f"Vaga reservada: {aula}.")
        return redirect("agenda")


class CancelarReservaView(DaAgenda):
    def post(self, request, pk):
        aula = self.aula(pk)
        if aula.comecou:
            messages.error(request, "Esta aula já começou: a reserva não pode ser cancelada.")
        else:
            Reserva.objects.filter(aula=aula, membro=self.membro).delete()
            messages.success(request, "Reserva cancelada.")
        return redirect("agenda")


class LiberarAgendaView(ProfessorMixin, View):
    def post(self, request):
        dias = request.POST.get("dias", "")
        dias = int(dias) if dias.isascii() and dias.isdigit() and len(dias) <= 2 else 0
        if not 1 <= dias <= DIAS_MAXIMOS_DA_AGENDA:
            messages.error(request, f"Informe de 1 a {DIAS_MAXIMOS_DA_AGENDA} dias.")
        else:
            novas = liberar_agenda(self.membro.academia, dias)
            messages.success(request, f"Agenda liberada: {novas} aulas novas.")
        return redirect("agenda")


class CancelarAulaView(ProfessorMixin, DaAgenda):
    def post(self, request, pk):
        aula = self.aula(pk)
        aula.cancelada = request.POST.get("acao") != "reativar"
        aula.save(update_fields=["cancelada"])
        messages.success(request, "Aula cancelada." if aula.cancelada else "Aula reativada.")
        return redirect("agenda")
