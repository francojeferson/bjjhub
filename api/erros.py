import logging

from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger("bjjhub.api")


def tratar(exc, context):
    """Erros previstos seguem o padrão do DRF. O resto vira 500 sem detalhes."""
    resposta = exception_handler(exc, context)
    if resposta is None:
        # Só o tipo: a mensagem de uma exceção pode carregar dado pessoal.
        logger.error("Falha interna em %s: %s", context["request"].path, type(exc).__name__)
        return Response({"detail": "Erro interno. A falha foi registrada."}, status=500)
    return resposta
