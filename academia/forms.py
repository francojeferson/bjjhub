from django import forms
from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.db import transaction

from .acesso import GRUPO_ALUNO
from .models import Membro

DATA = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class MembroForm(forms.ModelForm):
    usuario_login = forms.CharField(
        label="Usuário para entrar no app (opcional)", max_length=150, required=False
    )
    senha_inicial = forms.CharField(
        label="Senha inicial",
        required=False,
        widget=forms.PasswordInput,
        help_text="O aluno troca a senha depois de entrar.",
    )

    class Meta:
        model = Membro
        fields = [
            "nome",
            "nascimento",
            "faixa",
            "graus",
            "faixa_desde",
            "presencas_anteriores",
            "matriculado_em",
            "ativo",
            "plano_valido_ate",
        ]
        widgets = {
            "nascimento": DATA,
            "faixa_desde": DATA,
            "matriculado_em": DATA,
            "plano_valido_ate": DATA,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.usuario_id:  # a conta já existe
            del self.fields["usuario_login"]
            del self.fields["senha_inicial"]

    def clean(self):
        dados = super().clean()
        login = (dados.get("usuario_login") or "").strip()
        if not login:
            return dados
        if User.objects.filter(username__iexact=login).exists():
            self.add_error("usuario_login", "Este usuário já existe.")
        try:
            validate_password(dados.get("senha_inicial") or "", User(username=login))
        except forms.ValidationError as erro:
            self.add_error("senha_inicial", erro)
        return dados

    @transaction.atomic
    def save(self, commit=True):
        membro = super().save(commit=False)
        login = (self.cleaned_data.get("usuario_login") or "").strip()
        if login:
            membro.usuario = User.objects.create_user(
                username=login, password=self.cleaned_data["senha_inicial"]
            )
            membro.usuario.groups.add(Group.objects.get(name=GRUPO_ALUNO))
        membro.save()
        return membro
