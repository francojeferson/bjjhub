from datetime import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

from . import regras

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


SEM_ESPACO_NEM_ACENTO = RegexValidator(
    r"^[!-~]*$", "A chave não tem espaços nem acentos. Telefone: +55 e o número."
)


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
    pix_chave = models.CharField(
        "chave Pix", max_length=77, blank=True, validators=[SEM_ESPACO_NEM_ACENTO]
    )
    pix_nome = models.CharField("nome de quem recebe", max_length=25, blank=True)
    pix_cidade = models.CharField("cidade de quem recebe", max_length=15, blank=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class Turma(models.Model):
    DIAS = [
        (0, "Segunda"),
        (1, "Terça"),
        (2, "Quarta"),
        (3, "Quinta"),
        (4, "Sexta"),
        (5, "Sábado"),
        (6, "Domingo"),
    ]

    academia = models.ForeignKey(Academia, on_delete=models.CASCADE, related_name="turmas")
    nome = models.CharField("nome", max_length=60)
    dia = models.PositiveSmallIntegerField("dia da semana", choices=DIAS)
    inicio = models.TimeField("começa às")
    fim = models.TimeField("termina às")
    vagas = models.PositiveSmallIntegerField(
        "vagas por aula", default=20, validators=[MinValueValidator(1), MaxValueValidator(200)]
    )

    class Meta:
        ordering = ["dia", "inicio"]

    def __str__(self):
        return f"{self.nome} ({self.get_dia_display()} {self.inicio:%H:%M})"

    def clean(self):
        if self.inicio and self.fim and self.fim <= self.inicio:
            raise ValidationError({"fim": "O fim deve ser depois do início."})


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
    plano_valido_ate = models.DateField(
        "plano válido até", null=True, blank=True, help_text="Vazio: sem cobrança."
    )
    trancado_desde = models.DateField("trancado desde", null=True, blank=True)
    responsavel_nome = models.CharField("responsável (menor de 18)", max_length=120, blank=True)
    responsavel_contato = models.CharField("contato do responsável", max_length=60, blank=True)
    situacao_faixa_preta = models.CharField(
        "registro de faixa-preta", max_length=20, blank=True, choices=Situacao.choices
    )
    conferido_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome

    @property
    def menor(self):
        return regras.idade_real(self.nascimento, timezone.localdate()) < 18

    def clean(self):
        """Vale para a tela, o CSV, a API e o Admin."""
        super().clean()
        completo = self.responsavel_nome and self.responsavel_contato
        if self.nascimento and self.menor and not completo:
            raise ValidationError(
                {"responsavel_nome": "Menor de 18 anos: informe o responsável e o contato."}
            )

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
        if antes and (self.faixa, self.graus) != (antes["faixa"], antes["graus"]):
            trocou_de_faixa = self.faixa != antes["faixa"]
            Graduacao.objects.create(
                membro=self,
                faixa=self.faixa,
                graus=self.graus,
                data=self.faixa_desde if trocou_de_faixa else timezone.localdate(),
            )


class Graduacao(models.Model):
    """Uma faixa ou um grau recebido. O Membro grava sozinho quando um dos dois muda."""

    membro = models.ForeignKey(Membro, on_delete=models.CASCADE, related_name="graduacoes")
    faixa = models.CharField(max_length=20, choices=Faixa.choices)
    graus = models.PositiveSmallIntegerField()
    data = models.DateField()

    class Meta:
        ordering = ["-data", "-id"]

    def __str__(self):
        return f"{self.membro}: {self.get_faixa_display()}, {self.graus}º grau"


class Pagamento(models.Model):
    """Um recebimento registrado à mão pelo professor."""

    class Forma(models.TextChoices):
        PIX = "pix", "Pix"
        DINHEIRO = "dinheiro", "Dinheiro"
        CARTAO = "cartao", "Cartão"
        OUTRO = "outro", "Outro"

    membro = models.ForeignKey(Membro, on_delete=models.CASCADE, related_name="pagamentos")
    data = models.DateField("data", default=timezone.localdate)
    valor = models.DecimalField(
        "valor (R$)", max_digits=8, decimal_places=2, validators=[MinValueValidator(0)]
    )
    forma = models.CharField("forma", max_length=10, choices=Forma.choices)
    meses = models.PositiveSmallIntegerField(
        "meses", default=1, validators=[MinValueValidator(1), MaxValueValidator(12)]
    )
    valido_ate = models.DateField("plano válido até")
    registrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )

    class Meta:
        ordering = ["-data", "-id"]

    def __str__(self):
        return f"{self.membro}: R$ {self.valor} em {self.data:%d/%m/%Y}"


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
    turma = models.ForeignKey(Turma, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-momento"]

    def __str__(self):
        return f"{self.membro} em {timezone.localtime(self.momento):%d/%m/%Y %H:%M}"


class Aula(models.Model):
    """Uma turma numa data: o que o professor libera para reserva."""

    turma = models.ForeignKey(Turma, on_delete=models.CASCADE, related_name="aulas")
    data = models.DateField("data")
    vagas = models.PositiveSmallIntegerField("vagas")
    cancelada = models.BooleanField("cancelada", default=False)

    class Meta:
        ordering = ["data", "turma__inicio"]
        constraints = [
            models.UniqueConstraint(fields=["turma", "data"], name="uma_aula_por_turma_e_dia")
        ]

    def __str__(self):
        return f"{self.turma.nome} em {self.data:%d/%m/%Y}"

    @property
    def comecou(self):
        inicio = timezone.make_aware(datetime.combine(self.data, self.turma.inicio))
        return timezone.now() >= inicio


class Reserva(models.Model):
    """O lugar na aula. A ordem de chegada decide quem tem vaga e quem espera."""

    aula = models.ForeignKey(Aula, on_delete=models.CASCADE, related_name="reservas")
    membro = models.ForeignKey(Membro, on_delete=models.CASCADE, related_name="reservas")
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["criada_em", "id"]
        constraints = [
            models.UniqueConstraint(fields=["aula", "membro"], name="uma_reserva_por_aula")
        ]

    def __str__(self):
        return f"{self.membro} na {self.aula}"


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
    tep = models.PositiveSmallIntegerField("TEP", validators=ESCALA)
    ttp = models.PositiveSmallIntegerField("TTP", validators=ESCALA)
    tdp = models.PositiveSmallIntegerField("TDP", validators=ESCALA)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["treino", "exercicio"], name="um_por_exercicio")
        ]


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
