from django.db import models


class Amostra(models.Model):
    """Uma linha da base de treino do modelo de evasão. Os dados são fictícios."""

    freq_30d = models.PositiveIntegerField("presenças em 30 dias")
    dias_sem_treinar = models.PositiveIntegerField("dias sem treinar")
    meses_academia = models.PositiveIntegerField("meses de academia")
    idade = models.PositiveIntegerField("idade")
    faixa_ordem = models.PositiveIntegerField("faixa (posição na escala)")
    evadiu = models.BooleanField("evadiu")

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"amostra {self.pk}"
