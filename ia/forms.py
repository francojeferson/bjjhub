from django import forms

from . import evasao
from .models import Amostra


class ImportarForm(forms.Form):
    arquivo = forms.FileField(label="Arquivo CSV")

    def clean_arquivo(self):
        arquivo = self.cleaned_data["arquivo"]
        if arquivo.size > 1_000_000:
            raise forms.ValidationError("O arquivo tem mais de 1 MB.")
        return arquivo


class InferenciaForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo, (minimo, maximo) in evasao.LIMITES.items():
            self.fields[campo] = forms.IntegerField(
                label=Amostra._meta.get_field(campo).verbose_name.capitalize(),
                min_value=minimo,
                max_value=maximo,
            )
