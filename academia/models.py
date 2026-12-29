from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

ESCALA = [MinValueValidator(1), MaxValueValidator(10)]  # TEP, TTP e TDP


def nao_no_futuro(data):
    """Validador de campo: vale para as telas, a API e o CSV."""
    if data > timezone.localdate():
        raise ValidationError("A data está no futuro.")


class Faixa(models.TextChoices):
    """Ordem da IBJJF: 13 faixas infantis (até 15 anos) e depois azul a preta."""

    BRANCA = "branca", "Branca"
    CINZA_BRANCA = "cinza-branca", "Cinza e branca"
    CINZA = "cinza", "Cinza"
    CINZA_PRETA = "cinza-preta", "Cinza e preta"
    AMARELA_BRANCA = "amarela-branca", "Amarela e branca"
    AMARELA = "amarela", "Amarela"
    AMARELA_PRETA = "amarela-preta", "Amarela e preta"
    LARANJA_BRANCA = "laranja-branca", "Laranja e branca"
    LARANJA = "laranja", "Laranja"
    LARANJA_PRETA = "laranja-preta", "Laranja e preta"
    VERDE_BRANCA = "verde-branca", "Verde e branca"
    VERDE = "verde", "Verde"
    VERDE_PRETA = "verde-preta", "Verde e preta"
    AZUL = "azul", "Azul"
    ROXA = "roxa", "Roxa"
    MARROM = "marrom", "Marrom"
    PRETA = "preta", "Preta"


class Situacao(models.TextChoices):
    """Resultado de uma consulta às fontes oficiais."""

    VALIDO = "valido", "VÁLIDO"
    VARIOS = "varios", "VÁRIOS REGISTROS"
    CANDIDATOS = "candidatos", "CANDIDATOS"
    REFINE = "refine", "REFINE A BUSCA"
    NAO_ENCONTRADO = "nao_encontrado", "NÃO ENCONTRADO"
    INDISPONIVEL = "indisponivel", "INDISPONÍVEL"
    SEM_CONSULTA = "sem_consulta", "SEM CONSULTA"


class Academia(models.Model):
    nome = models.CharField("nome", max_length=100)
    cidade = models.CharField("cidade", max_length=80, blank=True)
    latitude = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(-90), MaxValueValidator(90)]
    )
    longitude = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(-180), MaxValueValidator(180)]
    )
    raio_m = models.PositiveIntegerField(
        "raio do check-in (m)",
        default=150,
        validators=[MinValueValidator(30), MaxValueValidator(2000)],
    )
    fonte = models.CharField(
        max_length=10, blank=True, choices=[("IBJJF", "IBJJF"), ("CBJJ", "CBJJ")]
    )
    registro_externo = models.PositiveIntegerField("registro na fonte", null=True, blank=True)
    situacao = models.CharField("situação", max_length=20, blank=True, choices=Situacao.choices)
    conferida_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class Membro(models.Model):
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="membro",
        verbose_name="conta",
    )
    academia = models.ForeignKey(Academia, on_delete=models.PROTECT, related_name="membros")
    nome = models.CharField("nome", max_length=120)
    nascimento = models.DateField("nascimento", validators=[nao_no_futuro])
    faixa = models.CharField("faixa", max_length=20, choices=Faixa.choices, default=Faixa.BRANCA)
    graus = models.PositiveSmallIntegerField("graus", default=0, validators=[MaxValueValidator(6)])
    faixa_desde = models.DateField(
        "na faixa desde", default=timezone.localdate, validators=[nao_no_futuro]
    )
    presencas_anteriores = models.PositiveIntegerField("presenças anteriores", default=0)
    matriculado_em = models.DateField(
        "matriculado em", default=timezone.localdate, validators=[nao_no_futuro]
    )
    ativo = models.BooleanField("ativo", default=True)
    plano_valido_ate = models.DateField("plano válido até", null=True, blank=True)
    situacao_faixa_preta = models.CharField(
        "registro de faixa-preta", max_length=20, blank=True, choices=Situacao.choices
    )
    conferido_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome

    def save(self, *args, **kwargs):
        campos = ("nome", "faixa", "graus", "faixa_desde", "presencas_anteriores")
        antes = Membro.objects.filter(pk=self.pk).values(*campos).first() if self.pk else None
        if antes and self.faixa != antes["faixa"]:
            # Faixa nova: a data, o saldo e os graus da anterior não valem mais. O que foi
            # informado junto com a troca é respeitado.
            if self.faixa_desde == antes["faixa_desde"]:
                self.faixa_desde = timezone.localdate()
            if self.presencas_anteriores == antes["presencas_anteriores"]:
                self.presencas_anteriores = 0
            if self.graus == antes["graus"]:
                self.graus = 0
        if antes and (self.nome, self.faixa) != (antes["nome"], antes["faixa"]):
            # A conferência valia para o nome anterior.
            self.situacao_faixa_preta, self.conferido_em = "", None
        super().save(*args, **kwargs)


class Entrada(models.Model):
    """Um check-in. Uma entrada liberada é a presença do dia."""

    membro = models.ForeignKey(Membro, on_delete=models.CASCADE, related_name="entradas")
    momento = models.DateTimeField(default=timezone.now)
    liberada = models.BooleanField()
    motivo = models.CharField(max_length=120, blank=True)
    distancia_m = models.PositiveIntegerField("distância (m)", null=True, blank=True)
    precisao_m = models.PositiveIntegerField("precisão do GPS (m)", null=True, blank=True)
    foto = models.ImageField(upload_to="checkins/%Y/%m", blank=True)
    lancada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )

    class Meta:
        ordering = ["-momento"]

    def __str__(self):
        return f"{self.membro} em {timezone.localtime(self.momento):%d/%m/%Y %H:%M}"


class Treino(models.Model):
    class Tipo(models.TextChoices):
        AULA = "aula", "Aula"
        DRILL = "drill", "Drill"
        CONDICIONAMENTO = "condicionamento", "Condicionamento"

    class Intensidade(models.TextChoices):
        SEM = "sem", "Sem intensidade"
        BAIXA = "baixa", "Baixa"
        MODERADA = "moderada", "Moderada"
        ALTA = "alta", "Alta"

    membro = models.ForeignKey(Membro, on_delete=models.CASCADE, related_name="treinos")
    data = models.DateField("data", default=timezone.localdate, validators=[nao_no_futuro])
    tipo = models.CharField("tipo", max_length=20, choices=Tipo.choices, default=Tipo.AULA)
    intensidade = models.CharField(
        "intensidade", max_length=10, choices=Intensidade.choices, blank=True
    )
    tep = models.PositiveSmallIntegerField(
        "TEP (esforço)", null=True, blank=True, validators=ESCALA
    )
    ttp = models.PositiveSmallIntegerField(
        "TTP (técnica)", null=True, blank=True, validators=ESCALA
    )
    tdp = models.PositiveSmallIntegerField(
        "TDP (desconforto)", null=True, blank=True, validators=ESCALA
    )
    notas = models.TextField("notas", blank=True, max_length=1000)
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )

    class Meta:
        ordering = ["-data", "-id"]

    def __str__(self):
        return f"{self.membro} em {self.data:%d/%m/%Y}"


class RegistroExercicio(models.Model):
    """Uma linha da planilha de condicionamento. A ordem dos exercícios é a da planilha."""

    class Exercicio(models.TextChoices):
        COMPRESSAO = "compressao", "Compressão no chão"
        TROCA_BASE = "troca_base", "Troca de base com pontapé"
        SPRAWL = "sprawl", "Sprawl com rolamento"
        PRANCHA = "prancha", "Prancha alternada"
        ESCALADOR = "escalador", "Escalador com chute"
        ROTACAO = "rotacao", "Rotação lateral"

    treino = models.ForeignKey(Treino, on_delete=models.CASCADE, related_name="exercicios")
    exercicio = models.CharField("exercício", max_length=20, choices=Exercicio.choices)
    nivel = models.PositiveSmallIntegerField(
        "nível", default=1, validators=[MinValueValidator(1), MaxValueValidator(3)]
    )
    repeticoes = models.PositiveIntegerField("repetições (pior série)")
    batimentos = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(30), MaxValueValidator(250)]
    )
    tep = models.PositiveSmallIntegerField("TEP", validators=ESCALA)
    ttp = models.PositiveSmallIntegerField("TTP", validators=ESCALA)
    tdp = models.PositiveSmallIntegerField("TDP", validators=ESCALA)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["treino", "exercicio"], name="um_por_exercicio")
        ]


class AmostraFC(models.Model):
    treino = models.ForeignKey(Treino, on_delete=models.CASCADE, related_name="amostras_fc")
    ordem = models.PositiveIntegerField()
    bpm = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ["ordem"]


class Conteudo(models.Model):
    class Serie(models.TextChoices):
        GUARDA = "guarda", "Guarda"
        CONDICIONAMENTO = "condicionamento", "Condicionamento"
        OUTRO = "outro", "Outro"

    titulo = models.CharField("título", max_length=120)
    serie = models.CharField("série", max_length=20, choices=Serie.choices, default=Serie.OUTRO)
    ordem = models.PositiveIntegerField(default=0)
    arquivo = models.CharField(
        max_length=255, blank=True, help_text="Caminho dentro da pasta BJJHUB_MIDIA."
    )
    link = models.URLField(blank=True)
    credito = models.CharField("crédito", max_length=200, blank=True)

    class Meta:
        ordering = ["serie", "ordem", "titulo"]
        verbose_name = "conteúdo"

    def __str__(self):
        return self.titulo
