"""Registra no catálogo os vídeos das pastas de origem. Rodar de novo não duplica."""

import re

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from academia.models import Conteudo

# (pasta dentro de BJJHUB_MIDIA, série, crédito)
ORIGENS = [
    ("bjj-bruno-malfacine-guarda/assets", Conteudo.Serie.GUARDA, "Bruno Malfacine"),
    (
        "condicionamento-tatico-bjj/assets/movimentos",
        Conteudo.Serie.CONDICIONAMENTO,
        "Condicionamento Tático BJJ",
    ),
]


def _titulo(nome):
    return re.sub(r"^[\d-]+", "", nome).replace("-", " ").strip().capitalize()


class Command(BaseCommand):
    help = "Registra os vídeos .mp4 das pastas de origem (variável BJJHUB_MIDIA)."

    def handle(self, *args, **options):
        raiz = settings.MIDIA_DIR
        if not raiz or not raiz.is_dir():
            raise CommandError("Defina BJJHUB_MIDIA com a pasta que contém os vídeos.")
        novos = 0
        for pasta, serie, credito in ORIGENS:
            base = raiz / pasta
            for ordem, video in enumerate(sorted(base.rglob("*.mp4")), start=1):
                titulo = _titulo(video.stem)
                if video.parent != base:  # subpasta: "01-aquecimento" vira prefixo
                    titulo = f"{_titulo(video.parent.name)}: {titulo}"
                _, criado = Conteudo.objects.get_or_create(
                    arquivo=video.relative_to(raiz).as_posix(),
                    defaults={
                        "titulo": titulo,
                        "serie": serie,
                        "ordem": ordem,
                        "credito": credito,
                    },
                )
                novos += criado
        self.stdout.write(f"{novos} vídeos registrados.")
