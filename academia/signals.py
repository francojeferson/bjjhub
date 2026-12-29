"""O que precisa sumir junto com o registro: a conta do membro e a foto da entrada.

Sinais, e não delete(), para valer também na exclusão em cascata e no Admin.
"""

from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import Entrada, Membro


@receiver(post_delete, sender=Membro)
def apagar_conta(sender, instance, **kwargs):
    usuario = instance.usuario
    if usuario and not (usuario.is_staff or usuario.is_superuser):
        usuario.delete()


@receiver(post_delete, sender=Entrada)
def apagar_foto(sender, instance, **kwargs):
    if instance.foto:
        armazenamento, nome = instance.foto.storage, instance.foto.name
        transaction.on_commit(lambda: armazenamento.delete(nome))
