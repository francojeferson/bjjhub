"""Quem pode o quê. Os papéis são grupos do Django; a academia vem do Membro."""

from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied

GRUPO_PROFESSOR = "Professor"
GRUPO_ALUNO = "Aluno"


def membro_do(user):
    """O Membro ligado à conta, ou None."""
    if not user.is_authenticated:
        return None
    return getattr(user, "membro", None)


def eh_professor(user):
    return membro_do(user) is not None and user.groups.filter(name=GRUPO_PROFESSOR).exists()


def contexto(request):
    """Variáveis que o menu usa em todas as telas."""
    membro = membro_do(request.user)
    return {"membro_atual": membro, "eh_professor": eh_professor(request.user)}


class MembroMixin(LoginRequiredMixin):
    """Exige login e um Membro. Define self.membro."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        self.membro = membro_do(request.user)
        if self.membro is None:
            raise PermissionDenied("Sua conta não está ligada a um membro de academia.")
        self.verificar(request)
        return super().dispatch(request, *args, **kwargs)

    def verificar(self, request):
        """Regra extra das subclasses."""


class ProfessorMixin(MembroMixin):
    def verificar(self, request):
        if not eh_professor(request.user):
            raise PermissionDenied("Esta tela é apenas do professor.")
