"""Entrega de vídeos com pedidos parciais (Range), que o Django não atende sozinho.

Sem eles, o navegador não avança no vídeo. O caminho vem sempre do banco, nunca da URL.
"""

import mimetypes
import re

from django.conf import settings
from django.http import FileResponse, HttpResponse, StreamingHttpResponse

FAIXA = re.compile(r"bytes=(\d*)-(\d*)")
BLOCO = 1024 * 1024
# Teto de um pedido parcial. O navegador pede o resto depois; sem o teto, um vídeo parado
# prende uma das poucas threads do servidor.
MAXIMO_POR_PEDIDO = 4 * BLOCO


def caminho_do_video(conteudo):
    """O arquivo dentro de MIDIA_DIR, ou None se não existe ou aponta para fora."""
    if not settings.MIDIA_DIR or not conteudo.arquivo:
        return None
    raiz = settings.MIDIA_DIR.resolve()
    caminho = (raiz / conteudo.arquivo).resolve()
    return caminho if caminho.is_relative_to(raiz) and caminho.is_file() else None


def _pedacos(caminho, inicio, restante):
    with caminho.open("rb") as arquivo:
        arquivo.seek(inicio)
        while restante > 0 and (dados := arquivo.read(min(BLOCO, restante))):
            restante -= len(dados)
            yield dados


def responder(request, caminho):
    tipo = mimetypes.guess_type(caminho.name)[0] or "application/octet-stream"
    tamanho = caminho.stat().st_size
    pedido = FAIXA.fullmatch(request.headers.get("Range", "").strip())
    if not pedido or pedido.group(1) == pedido.group(2) == "":
        resposta = FileResponse(caminho.open("rb"), content_type=tipo)
        resposta["Accept-Ranges"] = "bytes"
        return resposta
    primeiro, ultimo = pedido.groups()
    if primeiro:
        inicio = int(primeiro)
        fim = min(int(ultimo) if ultimo else tamanho - 1, tamanho - 1)
    else:  # "bytes=-N": os últimos N
        inicio, fim = max(tamanho - int(ultimo), 0), tamanho - 1
    if inicio > fim or inicio >= tamanho:
        resposta = HttpResponse(status=416)
        resposta["Content-Range"] = f"bytes */{tamanho}"
        return resposta
    fim = min(fim, inicio + MAXIMO_POR_PEDIDO - 1)
    total = fim - inicio + 1
    resposta = StreamingHttpResponse(
        _pedacos(caminho, inicio, total), status=206, content_type=tipo
    )
    resposta["Content-Range"] = f"bytes {inicio}-{fim}/{tamanho}"
    resposta["Content-Length"] = str(total)
    resposta["Accept-Ranges"] = "bytes"
    return resposta
