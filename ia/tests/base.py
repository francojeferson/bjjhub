import tempfile
from pathlib import Path

from django.core.cache import cache
from django.test import override_settings


class ModeloTemporario:
    """Cada teste grava o modelo em uma pasta própria, e nunca em var/."""

    def setUp(self):
        super().setUp()
        cache.clear()
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        ajuste = override_settings(MODELO_EVASAO=Path(pasta.name) / "modelo.joblib")
        ajuste.enable()
        self.addCleanup(ajuste.disable)
