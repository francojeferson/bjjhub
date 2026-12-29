from django import forms
from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.db import transaction

from .acesso import GRUPO_ALUNO
from .models import Academia, Membro, Pagamento, RegistroExercicio, Treino, Turma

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
            "responsavel_nome",
            "responsavel_contato",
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


class PagamentoForm(forms.ModelForm):
    # O vencimento que a tela mostrou, para não registrar o mesmo pagamento duas vezes.
    vencimento = forms.DateField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Pagamento
        fields = ["valor", "forma", "meses"]


class PixForm(forms.ModelForm):
    class Meta:
        model = Academia
        fields = ["pix_chave", "pix_nome", "pix_cidade"]

    def clean(self):
        dados = super().clean()
        if dados.get("pix_chave") and not (dados.get("pix_nome") and dados.get("pix_cidade")):
            raise forms.ValidationError("Com a chave, informe o nome de quem recebe e a cidade.")
        return dados


class TurmaForm(forms.ModelForm):
    class Meta:
        model = Turma
        fields = ["nome", "dia", "inicio", "fim", "vagas"]
        widgets = {
            "inicio": forms.TimeInput(attrs={"type": "time"}),
            "fim": forms.TimeInput(attrs={"type": "time"}),
        }


class CheckinForm(forms.Form):
    # Texto livre de propósito: a validação fica em regras.numero, que nunca falha.
    latitude = forms.CharField(required=False, widget=forms.HiddenInput)
    longitude = forms.CharField(required=False, widget=forms.HiddenInput)
    precisao = forms.CharField(required=False, widget=forms.HiddenInput)
    foto = forms.FileField(
        label="Foto (opcional)",
        required=False,
        widget=forms.FileInput(attrs={"accept": "image/*", "capture": "user"}),
    )


class LocalForm(forms.ModelForm):
    class Meta:
        model = Academia
        fields = ["latitude", "longitude", "raio_m"]
        widgets = {"latitude": forms.HiddenInput, "longitude": forms.HiddenInput}

    def clean(self):
        dados = super().clean()
        if dados.get("latitude") is None or dados.get("longitude") is None:
            raise forms.ValidationError("Permita o acesso à localização.")
        return dados


class ArquivoForm(forms.Form):
    arquivo = forms.FileField(label="Arquivo")

    def clean_arquivo(self):
        arquivo = self.cleaned_data["arquivo"]
        if arquivo.size > 1_000_000:
            raise forms.ValidationError("O arquivo tem mais de 1 MB.")
        return arquivo


class TreinoForm(forms.ModelForm):
    class Meta:
        model = Treino
        fields = ["data", "tipo", "intensidade", "tep", "ttp", "tdp", "notas"]
        widgets = {"data": DATA, "notas": forms.Textarea(attrs={"rows": 2})}


class ExercicioForm(forms.ModelForm):
    class Meta:
        model = RegistroExercicio
        fields = ["exercicio", "nivel", "repeticoes", "tep", "ttp", "tdp"]


Exercicios = forms.inlineformset_factory(
    Treino, RegistroExercicio, form=ExercicioForm, extra=6, max_num=6, can_delete=False
)


def exercicios_da_planilha(dados=None, treino=None):
    """Formulário com os 6 exercícios já listados. Linha não preenchida é ignorada."""
    iniciais = [
        {"exercicio": valor, "nivel": 1} for valor, _ in RegistroExercicio.Exercicio.choices
    ]
    return Exercicios(dados, instance=treino or Treino(), initial=iniciais)
