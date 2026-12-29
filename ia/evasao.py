"""Risco de evasão com KNN, no fluxo da aula 5: importar, treinar, avaliar, inferir."""

import csv
import io
import random

import joblib
import pandas as pd
from django.conf import settings
from django.db import transaction
from sklearn.metrics import (
    accuracy_score,
    auc,
    confusion_matrix,
    precision_recall_curve,
    roc_curve,
)
from sklearn.model_selection import GridSearchCV, train_test_split
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from academia.servicos import ler_texto

from .models import Amostra

LIMITES = {
    "freq_30d": (0, 31),
    "dias_sem_treinar": (0, 3650),
    "meses_academia": (0, 1200),
    "idade": (3, 100),
    "faixa_ordem": (0, 16),
}
CAMPOS = tuple(LIMITES)
MINIMO_POR_CLASSE = 10
BOOLEANOS = {"0": False, "1": True, "não": False, "nao": False, "sim": True}


class ModeloNaoTreinado(Exception):
    def __str__(self):
        return "Ainda não há modelo: treine o modelo antes."


def gerar_dados(n=300, semente=42):
    """Base fictícia: quem evadiu vinha treinando pouco. 8% de ruído nos rótulos."""
    sorteio = random.Random(semente)
    dados = []
    for _ in range(n):
        evadiu = sorteio.random() < 0.35
        if evadiu:
            freq, dias, meses = (
                sorteio.randint(0, 5),
                sorteio.randint(10, 90),
                sorteio.randint(0, 36),
            )
        else:
            freq, dias, meses = (
                sorteio.randint(4, 20),
                sorteio.randint(0, 12),
                sorteio.randint(1, 120),
            )
        idade = sorteio.randint(6, 55)
        faixa = sorteio.randint(0, 12) if idade < 16 else sorteio.choice([0, 13, 14, 15, 16])
        if sorteio.random() < 0.08:
            evadiu = not evadiu
        valores = (freq, dias, meses, idade, faixa)
        dados.append({**dict(zip(CAMPOS, valores, strict=True)), "evadiu": evadiu})
    return dados


def _linha(numero, linha):
    registro = {}
    for campo, (minimo, maximo) in LIMITES.items():
        texto = linha[campo].strip()
        if not texto.isdigit() or not minimo <= int(texto) <= maximo:
            raise ValueError(f"Linha {numero}: {campo} deve ser um inteiro de {minimo} a {maximo}.")
        registro[campo] = int(texto)
    evadiu = linha["evadiu"].strip().lower()
    if evadiu not in BOOLEANOS:
        raise ValueError(f"Linha {numero}: evadiu deve ser 0, 1, sim ou não.")
    return Amostra(evadiu=BOOLEANOS[evadiu], **registro)


def importar_csv(arquivo):
    """Valida o arquivo inteiro e só então troca a tabela. Devolve o total de linhas."""
    colunas = [*CAMPOS, "evadiu"]
    try:
        tabela = pd.read_csv(
            io.StringIO(ler_texto(arquivo)),
            sep=None,  # aceita ponto e vírgula ou vírgula
            engine="python",
            dtype=str,
            keep_default_na=False,
        )
    except (ValueError, csv.Error) as erro:
        raise ValueError("Não foi possível ler o arquivo CSV.") from erro
    tabela.columns = [str(coluna).strip().lower() for coluna in tabela.columns]
    if list(tabela.columns) != colunas:
        raise ValueError(f"O CSV precisa das colunas {';'.join(colunas)}. Nada foi alterado.")
    amostras = [_linha(n, linha) for n, linha in enumerate(tabela.to_dict("records"), start=2)]
    evadidos = sum(amostra.evadiu for amostra in amostras)
    if min(evadidos, len(amostras) - evadidos) < MINIMO_POR_CLASSE:
        raise ValueError(
            f"O CSV precisa de {MINIMO_POR_CLASSE} linhas ou mais por classe. Nada foi alterado."
        )
    with transaction.atomic():
        Amostra.objects.all().delete()
        Amostra.objects.bulk_create(amostras)
    settings.MODELO_EVASAO.unlink(missing_ok=True)  # o modelo antigo não vale para os dados novos
    return len(amostras)


def treinar():
    """70% treino, 15% validação, 15% teste, com busca de parâmetros. Grava o modelo."""
    tabela = pd.DataFrame(Amostra.objects.values(*CAMPOS, "evadiu"))
    if tabela.empty or tabela["evadiu"].value_counts().reindex([False, True]).min() < 10:
        raise ValueError("Importe uma base com 10 linhas ou mais de cada classe antes de treinar.")
    x, y = tabela[list(CAMPOS)], tabela["evadiu"].astype(bool)
    x_treino, x_resto, y_treino, y_resto = train_test_split(
        x, y, test_size=0.30, random_state=42, stratify=y
    )
    x_val, x_teste, y_val, y_teste = train_test_split(
        x_resto, y_resto, test_size=0.50, random_state=42, stratify=y_resto
    )
    busca = GridSearchCV(
        Pipeline([("escala", StandardScaler()), ("knn", KNeighborsClassifier())]),
        {
            "knn__n_neighbors": [3, 5, 7, 9],
            "knn__weights": ["uniform", "distance"],
            "knn__metric": ["euclidean", "manhattan"],
        },
        cv=5,
    )
    busca.fit(x_treino, y_treino)
    modelo = busca.best_estimator_
    metricas = {
        "melhores": {chave.split("__")[1]: valor for chave, valor in busca.best_params_.items()},
        "acuracia_validacao": float(accuracy_score(y_val, modelo.predict(x_val))),
        "acuracia_teste": float(accuracy_score(y_teste, modelo.predict(x_teste))),
        "tamanhos": {"treino": len(x_treino), "validacao": len(x_val), "teste": len(x_teste)},
    }
    settings.MODELO_EVASAO.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {"modelo": modelo, "x_teste": x_teste, "y_teste": y_teste, "metricas": metricas},
        settings.MODELO_EVASAO,
    )
    return metricas


def carregar():
    """O arquivo é gravado só por treinar(): não carregue arquivos de outra origem."""
    if not settings.MODELO_EVASAO.exists():
        raise ModeloNaoTreinado
    return joblib.load(settings.MODELO_EVASAO)


def _probabilidades(modelo, x):
    return modelo.predict_proba(x)[:, list(modelo.classes_).index(True)]


def avaliar():
    """Métricas no conjunto de teste, que o treino não viu."""
    pacote = carregar()
    modelo, x, y = pacote["modelo"], pacote["x_teste"], pacote["y_teste"]
    probabilidades = _probabilidades(modelo, x)
    fpr, tpr, _ = roc_curve(y, probabilidades)
    precisao, revocacao, _ = precision_recall_curve(y, probabilidades)
    return {
        "matriz": confusion_matrix(y, modelo.predict(x), labels=[False, True]).tolist(),
        "fpr": fpr.tolist(),
        "tpr": tpr.tolist(),
        "auc_roc": float(auc(fpr, tpr)),
        "precisao": precisao.tolist(),
        "revocacao": revocacao.tolist(),
        "auc_pr": float(auc(revocacao, precisao)),
        "base_positivos": float(y.mean()),
    }


def prever(medidas, pacote=None):
    """(classe, probabilidade de evasão) para um conjunto de medidas."""
    pacote = pacote or carregar()
    x = pd.DataFrame([medidas])[list(CAMPOS)]
    probabilidade = float(_probabilidades(pacote["modelo"], x)[0])
    return ("risco" if probabilidade >= 0.5 else "sem_risco"), probabilidade
