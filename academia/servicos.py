"""Operações com banco usadas pelas telas e pela API."""

import io
import uuid
from collections import defaultdict
from datetime import datetime, timedelta

import pandas as pd
from dateutil.relativedelta import relativedelta
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Avg
from django.db.models.functions import TruncDate
from django.utils import timezone
from PIL import Image, ImageOps

from consulta.fontes import palavras

from . import regras
from .models import Aula, Entrada, Faixa, Membro, Pagamento, Reserva, Treino


def ler_texto(arquivo):
    """Texto de um arquivo enviado: UTF-8, com ou sem BOM, ou o cp1252 do Excel em português."""
    conteudo = arquivo.read()
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252")


def dias_com_entrada(membro, desde):
    """Quantos dias distintos têm entrada liberada a partir de uma data."""
    return (
        membro.entradas.filter(liberada=True, momento__date__gte=desde)
        .order_by()  # a ordenação padrão quebraria o distinct
        .annotate(dia=TruncDate("momento"))
        .values("dia")
        .distinct()
        .count()
    )


def presencas_na_faixa(membro):
    """Saldo anterior mais os dias presentes desde a faixa atual."""
    return membro.presencas_anteriores + dias_com_entrada(membro, membro.faixa_desde)


def elegibilidade_do_membro(membro, hoje=None):
    return regras.elegibilidade(
        membro.faixa,
        membro.nascimento,
        membro.faixa_desde,
        presencas_na_faixa(membro),
        hoje or timezone.localdate(),
    )


def taxas(treino):
    """(TEP, TTP, TDP). No condicionamento, a média dos exercícios registrados."""
    if treino.tipo == Treino.Tipo.CONDICIONAMENTO:
        medias = treino.exercicios.aggregate(tep=Avg("tep"), ttp=Avg("ttp"), tdp=Avg("tdp"))
        if medias["tep"] is not None:
            return tuple(round(medias[c], 1) for c in ("tep", "ttp", "tdp"))
    return (treino.tep, treino.ttp, treino.tdp)


FOTO_MAXIMA = 10_000_000  # bytes
PIXELS_MAXIMOS = 40_000_000  # um PNG pequeno pode declarar uma imagem de gigabytes


def processar_foto(arquivo):
    """JPEG novo, de até 1280 px e sem metadados (a foto original pode levar o GPS)."""
    if arquivo.size > FOTO_MAXIMA:
        raise ValueError("A foto tem mais de 10 MB.")
    try:
        with Image.open(arquivo) as original:
            if original.width * original.height > PIXELS_MAXIMOS:
                raise ValueError("imagem grande demais")
            girada = ImageOps.exif_transpose(original).convert("RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as erro:
        raise ValueError("Envie uma imagem.") from erro
    girada.thumbnail((1280, 1280))
    limpa = Image.new("RGB", girada.size)  # só os pixels
    limpa.paste(girada)
    saida = io.BytesIO()
    limpa.save(saida, "JPEG", quality=85)
    return ContentFile(saida.getvalue(), name=f"{uuid.uuid4().hex}.jpg")


def turmas_de_hoje(academia):
    return academia.turmas.filter(dia=timezone.localdate().weekday())


def _turma_agora(academia):
    return regras.turma_do_horario(turmas_de_hoje(academia), timezone.localtime().time())


def registrar_checkin(membro, latitude, longitude, precisao, foto=None):
    """Aplica as regras e grava a entrada. As coordenadas do aluno não são gravadas."""
    academia = membro.academia
    lat, lon = regras.numero(latitude, 90), regras.numero(longitude, 180)
    erro_gps = regras.numero(precisao, 100_000)
    localizada = academia.latitude is not None and academia.longitude is not None
    distancia = None
    if localizada and lat is not None and lon is not None:
        distancia = regras.distancia_m(lat, lon, academia.latitude, academia.longitude)
    liberada, motivo = regras.avaliar_checkin(
        membro.ativo,
        membro.plano_valido_ate,
        timezone.localdate(),
        distancia,
        erro_gps,
        academia.raio_m if localizada else None,
        membro.trancado_desde,
    )
    entrada = Entrada(
        membro=membro,
        turma=_turma_agora(academia),
        liberada=liberada,
        motivo=motivo,
        distancia_m=None if distancia is None else round(distancia),
        precisao_m=None if erro_gps is None or erro_gps < 0 else round(erro_gps),
    )
    if foto:
        conteudo = processar_foto(foto)
        entrada.foto.save(conteudo.name, conteudo, save=False)
    entrada.save()
    return entrada


def lancar_entrada(membro, usuario):
    """Entrada pelo professor. O bloqueio de matrícula e de mensalidade vale aqui também."""
    motivo = regras.impedimento(
        membro.ativo, membro.trancado_desde, membro.plano_valido_ate, timezone.localdate()
    )
    return Entrada.objects.create(
        membro=membro,
        turma=_turma_agora(membro.academia),
        liberada=not motivo,
        motivo=motivo or "Lançada pelo professor.",
        lancada_por=usuario,
    )


def importar_chamada(arquivo, academia, usuario):
    """TXT com um nome por linha. Confere todos os nomes antes de gravar.

    Devolve (presenças, bloqueios). Quem já tem presença hoje não ganha outra.
    """
    try:
        linhas = ler_texto(arquivo).splitlines()
    except UnicodeDecodeError as erro:
        raise ValueError("Envie um arquivo de texto.") from erro
    nomes = [(numero, linha) for numero, linha in enumerate(linhas, start=1) if linha.strip()]
    if not nomes:
        raise ValueError("O arquivo não tem nenhum nome.")
    if len(nomes) > 500:
        raise ValueError("Use no máximo 500 nomes por arquivo.")
    por_nome = defaultdict(list)
    for membro in academia.membros.filter(ativo=True):
        por_nome[" ".join(palavras(membro.nome))].append(membro)
    membros = []
    for numero, nome in nomes:
        achados = por_nome.get(" ".join(palavras(nome)), [])
        if len(achados) != 1:
            motivo = "há mais de um membro" if achados else "não há membro ativo"
            raise ValueError(f"Linha {numero}: {motivo} com este nome. Nada foi gravado.")
        membros.append(achados[0])
    presentes = set(
        Entrada.objects.filter(
            membro__academia=academia, liberada=True, momento__date=timezone.localdate()
        ).values_list("membro_id", flat=True)
    )
    with transaction.atomic():
        entradas = [
            lancar_entrada(membro, usuario)
            for membro in dict.fromkeys(membros)
            if membro.pk not in presentes
        ]
    liberadas = sum(entrada.liberada for entrada in entradas)
    return liberadas, len(entradas) - liberadas


DIAS_MAXIMOS_DA_AGENDA = 60


class ReservaBloqueada(Exception):
    """O motivo é o mesmo que impede o check-in: matrícula ou mensalidade."""


def liberar_agenda(academia, dias):
    """Cria as aulas dos próximos dias. A aula que já existe, cancelada ou não, fica como está."""
    hoje = timezone.localdate()
    turmas = list(academia.turmas.all())
    novas = 0
    for data in (hoje + timedelta(days=n) for n in range(dias)):
        for turma in turmas:
            if turma.dia == data.weekday():
                _, criada = Aula.objects.get_or_create(
                    turma=turma, data=data, defaults={"vagas": turma.vagas}
                )
                novas += criada
    return novas


def reservar(aula, membro):
    """Reserva o lugar e devolve a posição na ordem de chegada (acima das vagas é fila)."""
    if aula.cancelada:
        raise ValueError("Esta aula foi cancelada.")
    if aula.comecou:
        raise ValueError("Esta aula já começou.")
    motivo = regras.impedimento(
        membro.ativo, membro.trancado_desde, membro.plano_valido_ate, timezone.localdate()
    )
    if motivo:
        raise ReservaBloqueada(motivo)
    Reserva.objects.get_or_create(aula=aula, membro=membro)
    return list(aula.reservas.values_list("membro_id", flat=True)).index(membro.pk) + 1


@transaction.atomic
def registrar_pagamento(membro, usuario, valor, forma, meses, vencimento):
    """Estende o plano a partir do vencimento que a tela mostrou (None: a partir de hoje)."""
    # shortcut: somar meses a um dia 31 passa a vencer no 28; corrigir se a academia reclamar.
    novo = (vencimento or timezone.localdate()) + relativedelta(months=meses)
    # Só grava se o vencimento não mudou: um clique duplo não registra dois pagamentos.
    atual = Membro.objects.filter(pk=membro.pk, plano_valido_ate=vencimento)
    if not atual.update(plano_valido_ate=novo):
        raise ValueError("Este pagamento já foi registrado. Confira o vencimento.")
    return Pagamento.objects.create(
        membro=membro,
        valor=valor,
        forma=forma,
        meses=meses,
        valido_ate=novo,
        registrado_por=usuario,
    )


def alternar_trancamento(membro, hoje=None):
    """Tranca, ou destranca e devolve ao vencimento os dias parados."""
    hoje = hoje or timezone.localdate()
    if membro.trancado_desde:
        if membro.plano_valido_ate:
            membro.plano_valido_ate += timedelta(days=(hoje - membro.trancado_desde).days)
        membro.trancado_desde = None
    else:
        membro.trancado_desde = hoje
    membro.save(update_fields=["plano_valido_ate", "trancado_desde"])


COLUNAS_MEMBROS = [
    "nome",
    "nascimento",
    "faixa",
    "graus",
    "faixa_desde",
    "presencas_anteriores",
    "plano_valido_ate",
]
OPCIONAIS = {"matriculado_em", "responsavel_nome", "responsavel_contato"}
FAIXAS = {**{valor: valor for valor in Faixa.values}, **{r.lower(): v for v, r in Faixa.choices}}


def _data(texto, campo):
    for formato in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            pass
    raise ValueError(f"{campo} deve ser uma data dd/mm/aaaa.")


def _inteiro(texto, campo):
    if not texto:
        return 0
    if not texto.isdigit() or len(texto) > 6:
        raise ValueError(f"{campo} deve ser um número inteiro.")
    return int(texto)


def _membro(linha, academia):
    if linha["faixa"].lower() not in FAIXAS:
        raise ValueError("faixa desconhecida.")
    faixa_desde = linha["faixa_desde"]
    faixa_desde = _data(faixa_desde, "faixa_desde") if faixa_desde else timezone.localdate()
    matricula = linha.get("matriculado_em")
    plano = linha["plano_valido_ate"]
    membro = Membro(
        academia=academia,
        nome=linha["nome"],
        nascimento=_data(linha["nascimento"], "nascimento"),
        faixa=FAIXAS[linha["faixa"].lower()],
        graus=_inteiro(linha["graus"], "graus"),
        faixa_desde=faixa_desde,
        presencas_anteriores=_inteiro(linha["presencas_anteriores"], "presencas_anteriores"),
        # Sem data de matrícula, a da faixa atual é a informação mais antiga disponível.
        matriculado_em=_data(matricula, "matriculado_em") if matricula else faixa_desde,
        plano_valido_ate=_data(plano, "plano_valido_ate") if plano else None,
        responsavel_nome=linha.get("responsavel_nome", ""),
        responsavel_contato=linha.get("responsavel_contato", ""),
    )
    try:
        membro.full_clean(exclude=["academia", "usuario"])
    except ValidationError as erro:
        raise ValueError("; ".join(erro.messages)) from erro
    return membro


def importar_membros(arquivo, academia):
    """Valida o CSV inteiro e só então grava. Devolve o total de membros criados."""
    try:
        tabela = pd.read_csv(
            io.StringIO(ler_texto(arquivo)),
            sep=";",
            dtype=str,
            keep_default_na=False,
            nrows=2001,
        )
    except ValueError as erro:
        raise ValueError("Não foi possível ler o arquivo CSV.") from erro
    tabela.columns = [str(coluna).strip().lower() for coluna in tabela.columns]
    if set(tabela.columns) - OPCIONAIS != set(COLUNAS_MEMBROS):
        raise ValueError(f"O CSV precisa das colunas {';'.join(COLUNAS_MEMBROS)}.")
    if len(tabela) > 2000:
        raise ValueError("Importe no máximo 2000 membros por vez.")
    existentes = set(academia.membros.values_list("nome", "nascimento"))
    novos = []
    for numero, linha in enumerate(tabela.to_dict("records"), start=2):
        try:
            membro = _membro({c: str(v).strip() for c, v in linha.items()}, academia)
            if (membro.nome, membro.nascimento) in existentes:
                raise ValueError("este membro já existe.")
        except ValueError as erro:
            raise ValueError(f"Linha {numero}: {erro} Nada foi importado.") from erro
        existentes.add((membro.nome, membro.nascimento))
        novos.append(membro)
    with transaction.atomic():
        Membro.objects.bulk_create(novos)
    return len(novos)


def _celula(texto):
    """Impede que o Excel execute um nome como fórmula."""
    return f"'{texto}" if texto[:1] in "=+-@" else texto


def exportar_presencas(academia, inicio, fim):
    """CSV (ponto e vírgula, com BOM para o Excel): uma linha por membro e dia."""
    colunas = ["data", "membro", "faixa", "entradas"]
    registros = Entrada.objects.filter(
        membro__academia=academia,
        liberada=True,
        momento__date__gte=inicio,
        momento__date__lte=fim,
    ).values_list("momento", "membro__nome", "membro__faixa")
    linhas = [
        (timezone.localdate(momento), _celula(nome), Faixa(faixa).label)
        for momento, nome, faixa in registros
    ]
    tabela = pd.DataFrame(linhas, columns=colunas[:3])
    resumo = tabela.groupby(colunas[:3], sort=True).size().reset_index(name="entradas")
    resumo["data"] = resumo["data"].map(lambda dia: f"{dia:%d/%m/%Y}")
    return "\ufeff" + resumo.to_csv(sep=";", index=False, lineterminator="\r\n")


def sessoes_intensas(membro, limite=3):
    """(TTP, TDP, TEP) das últimas sessões de condicionamento moderadas ou altas."""
    treinos = membro.treinos.filter(
        tipo=Treino.Tipo.CONDICIONAMENTO,
        intensidade__in=[Treino.Intensidade.MODERADA, Treino.Intensidade.ALTA],
    )[:limite]
    return [(ttp, tdp, tep) for tep, ttp, tdp in map(taxas, treinos)]


def presencas_por_mes(membro, meses=6):
    """[(rótulo 'mm/aaaa', dias presentes)], do mês mais antigo ao atual."""
    hoje = timezone.localdate()
    ano, mes = hoje.year, hoje.month
    periodo = []
    for _ in range(meses):
        periodo.append((ano, mes))
        ano, mes = (ano, mes - 1) if mes > 1 else (ano - 1, 12)
    periodo.reverse()
    inicio = hoje.replace(year=periodo[0][0], month=periodo[0][1], day=1)
    dias = {
        timezone.localdate(momento)
        for momento in membro.entradas.filter(liberada=True, momento__date__gte=inicio).values_list(
            "momento", flat=True
        )
    }
    return [
        (f"{m:02d}/{a}", sum(1 for d in dias if (d.year, d.month) == (a, m))) for a, m in periodo
    ]
