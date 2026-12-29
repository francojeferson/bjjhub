from django.apps import AppConfig


class AcademiaConfig(AppConfig):
    name = "academia"
    verbose_name = "Academia"

    def ready(self):
        from . import signals  # noqa: F401  (registra os sinais)
