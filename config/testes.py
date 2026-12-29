import logging

from django.conf import settings
from django.test.runner import DiscoverRunner


class Silencioso(DiscoverRunner):
    """Sem logs no terminal e sem chave da Groq durante os testes."""

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        settings.GROQ_API_KEY = ""  # teste nunca usa a chave real nem a rede
        for nome in ("bjjhub", "axes"):
            registrador = logging.getLogger(nome)
            registrador.handlers = [logging.NullHandler()]
            registrador.propagate = False
