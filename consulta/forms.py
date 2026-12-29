from django import forms

from . import ranking

TIPOS = [("faixa_preta", "Faixa-preta"), ("equipe", "Equipe")]


class ConsultaForm(forms.Form):
    tipo = forms.ChoiceField(label="Procurar", choices=TIPOS)
    termo = forms.CharField(
        label="Nome", max_length=100, help_text="Nome e sobrenome, ou o nome da equipe."
    )


class RankingAtletaForm(forms.Form):
    fonte = forms.ChoiceField(choices=[(f, f) for f in ranking.SITES])
    nome = forms.CharField(label="Nome do atleta", min_length=3, max_length=100)
    categoria = forms.ChoiceField(choices=ranking.CATEGORIAS.items())
    sexo = forms.ChoiceField(choices=ranking.SEXOS.items())
    faixa = forms.ChoiceField(choices=ranking.FAIXAS.items())


class RankingEquipeForm(forms.Form):
    nome = forms.CharField(label="Nome da equipe", min_length=3, max_length=100)
