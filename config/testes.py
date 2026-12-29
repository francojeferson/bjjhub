import logging

from django.test.runner import DiscoverRunner


class Silencioso(DiscoverRunner):
    """Tira os logs do terminal durante os testes. assertLogs continua a funcionar."""

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        for nome in ("bjjhub", "axes"):
            registrador = logging.getLogger(nome)
            registrador.handlers = [logging.NullHandler()]
            registrador.propagate = False
