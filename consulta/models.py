from django.conf import settings
from django.db import models


class Cota(models.Model):
    """Quantas consultas à IBJJF e à CBJJ o usuário já fez no mês."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    mes = models.DateField()
    usadas = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["usuario", "mes"], name="uma_cota_por_mes")]
