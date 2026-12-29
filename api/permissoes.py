from rest_framework.permissions import BasePermission

from academia.acesso import eh_professor, membro_do


class TemMembro(BasePermission):
    message = "Sua conta não está ligada a um membro de academia."

    def has_permission(self, request, view):
        return membro_do(request.user) is not None


class EhProfessor(BasePermission):
    message = "Apenas o professor pode usar este endpoint."

    def has_permission(self, request, view):
        return eh_professor(request.user)
