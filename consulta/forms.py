from django import forms

TIPOS = [("faixa_preta", "Faixa-preta"), ("equipe", "Equipe")]


class ConsultaForm(forms.Form):
    tipo = forms.ChoiceField(label="Procurar", choices=TIPOS)
    termo = forms.CharField(
        label="Nome", max_length=100, help_text="Nome e sobrenome, ou o nome da equipe."
    )
