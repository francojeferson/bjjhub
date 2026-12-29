import logging

logger = logging.getLogger("bjjhub.api")


class LogDaApi:
    """Uma linha por requisição da API: método, rota, situação e usuário. Nunca o corpo."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        resposta = self.get_response(request)
        if request.path.startswith("/api/"):
            usuario = getattr(request, "user", None)
            logger.info(
                "%s %s %s usuario=%s",
                request.method,
                request.path,
                resposta.status_code,
                usuario.pk if usuario and usuario.is_authenticated else "-",
            )
        return resposta
