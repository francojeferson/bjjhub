# BJJHub

Central de consulta, check-in e diário de treino de jiu-jítsu, em Django.

O BJJHub responde 3 perguntas:

1. Este faixa-preta ou esta equipe tem registro na IBJJF ou na CBJJ?
2. Este aluno pode treinar hoje?
3. Como está o treino deste aluno?

## Mensalidade, turmas e matrícula

- O professor registra cada pagamento em **Cobrança**, com o botão **Recebi**. O botão estende o plano.
- Com 7 dias de atraso, o aluno vê um aviso. Com 15 dias, o app bloqueia a entrada. Coloque essa regra no contrato.
- O lançamento manual do professor segue o mesmo bloqueio.
- Um plano sem data de validade não tem cobrança.
- **Trancar** pausa o vencimento. **Destrancar** devolve os dias parados.
- Um menor de 18 anos precisa de um responsável no cadastro, e não vê a cobrança.
- Se o professor gravar uma chave em **Academia**, o aluno vê um Pix copia e cola e o QR code. A baixa continua manual.
- Em **Entradas**, o professor pode importar a chamada de um TXT, com um nome por linha.
- Cada aluno faz 10 consultas à IBJJF e à CBJJ por mês. O professor faz 30.

## Agenda e reserva de aulas

- O professor cadastra as turmas e as vagas em **Turmas**.
- Em **Agenda**, o professor libera os próximos dias, até 60.
- O aluno reserva o lugar. Sem vaga, o aluno entra na fila e sobe quando alguém desiste.
- O aluno com a mensalidade bloqueada, ou com a matrícula trancada, não reserva.
- O professor vê os nomes e quem já está presente, e pode cancelar uma aula.

## Os 3 serviços de IA

| Endpoint | Operação | Precisa de chave |
| --- | --- | --- |
| `POST /api/v1/ia/evasao/` | Classifica o risco de evasão com KNN | Não |
| `POST /api/v1/ia/treino-por-texto/` | Extrai um registro de treino de um texto livre | Sim, da Groq |
| `POST /api/v1/ia/resumo/` | Resume os últimos 30 dias de um aluno | Sim, da Groq |

A base do modelo de evasão é **fictícia**. As métricas não medem alunos reais.

## Executar no seu computador

Antes de começar, instale o [Git](https://git-scm.com/install/) e o [uv](https://docs.astral.sh/uv/getting-started/installation/). O `uv` instala o Python 3.14.

1. Clone o repositório e entre na pasta.
2. Instale as dependências:

   ```shell
   uv sync --locked
   ```

3. Copie o arquivo `.env.example` para `.env`.
4. Se você quiser testar os serviços da Groq, preencha `GROQ_API_KEY`. [Crie uma chave na Groq](https://console.groq.com/keys).
5. Crie o banco:

   ```shell
   uv run python manage.py migrate
   ```

6. Crie os dados fictícios e treine o modelo:

   ```shell
   uv run python manage.py preparar_demo
   ```

7. Inicie o servidor:

   ```shell
   uv run python manage.py runserver
   ```

8. Abra <http://127.0.0.1:8000>.

| Usuário | Senha | Papel |
| --- | --- | --- |
| `professor` | `Demo!2026bjj` | Professor da academia de demonstração |
| `aluno` | `Demo!2026bjj` | Aluno |

Para o Admin do Django, crie um administrador com `uv run python manage.py createsuperuser`.

Sem o `uv`, crie um ambiente virtual com Python 3.14 e use `pip install -r requirements.txt`.

## Usar a API

A documentação Swagger fica em <http://127.0.0.1:8000/api/v1/docs/>. No Swagger, clique em **Authorize** e informe o token.

Para obter um token, use o `curl`. No PowerShell, escreva `curl.exe`.

```shell
curl -d username=professor -d "password=Demo!2026bjj" http://127.0.0.1:8000/api/v1/auth/token/
```

Envie o campo `access` no cabeçalho `Authorization: Bearer <token>`.

Entrada válida para o serviço de evasão:

```json
{"freq_30d": 1, "dias_sem_treinar": 40, "meses_academia": 3, "idade": 22, "faixa_ordem": 0}
```

`faixa_ordem` é a posição da faixa na escala: 0 é branca e 13 é azul.

Entrada inválida, que devolve 400 com o erro de cada campo:

```json
{"freq_30d": 99, "idade": "abc"}
```

| Código | Significado |
| --- | --- |
| 400 | Dado inválido |
| 401 | Sem token ou token vencido |
| 403 | O seu papel não permite a operação |
| 404 | O registro não existe na sua academia |
| 429 | Requisições demais (aguarde um minuto), ou as consultas do mês acabaram |
| 502 | O serviço de IA externo respondeu errado |
| 503 | Falta a chave da Groq ou o modelo ainda não foi treinado |
| 504 | O serviço de IA externo demorou |

## Vídeos de treino (opcional)

Os vídeos não fazem parte deste repositório. Sem eles, o app funciona e o catálogo fica vazio.

Se você tiver as pastas de vídeo, informe em `BJJHUB_MIDIA` a pasta que contém os repositórios. Depois execute `uv run python manage.py importar_videos`. O Admin permite cadastrar outros conteúdos, por arquivo ou por link.

## Consulta IBJJF e CBJJ

A consulta usa endereços sem documentação pública, que podem mudar sem aviso. Os [termos de uso da IBJJF](https://ibjjf.com/terms-of-use) restringem o acesso automatizado. O app faz uma requisição apenas quando o usuário pede e não copia listas.

NÃO ENCONTRADO significa que o nome não está na resposta da fonte. Não significa fraude.

## Verificar o código

```shell
uv run python manage.py test
```

```shell
uv run ruff check .
```

Os testes não usam rede nem a chave da Groq.

## Publicar

**ATENÇÃO:** não cadastre alunos reais antes de publicar um aviso de privacidade e coletar o consentimento. O app guarda foto, dados de saúde e dados de menores.

O check-in precisa de HTTPS, porque o navegador só informa a localização em endereços seguros.

1. No `.env` do servidor, defina `DJANGO_DEBUG=0`, uma `DJANGO_SECRET_KEY` longa, `DJANGO_ALLOWED_HOSTS` e `DJANGO_CSRF_TRUSTED_ORIGINS`.
2. Junte os arquivos estáticos com `uv run python manage.py collectstatic`.
3. Crie o banco e o administrador com `migrate` e `createsuperuser`.
4. Inicie o servidor de produção:

   ```shell
   uv run waitress-serve --listen=127.0.0.1:8000 --trusted-proxy=127.0.0.1 --trusted-proxy-headers="x-forwarded-proto x-forwarded-for" config.wsgi:application
   ```

5. Coloque um proxy ou um túnel com HTTPS na frente do servidor, na mesma máquina. O comando do passo 4 confia no IP que este proxy informa.

Criar o primeiro professor, no Admin (`/admin/`), com a conta do passo 3:

1. Em **Academias**, adicione a academia.
2. Em **Usuários**, adicione a conta do professor e inclua o grupo `Professor`.
3. Em **Membros**, adicione o professor, com a academia do item 1 e a conta do item 2.

O professor entra no app, grava a localização em **Academia** e cadastra os alunos em **Membros**.

Com `DJANGO_DEBUG=0`, o comando `preparar_demo` exige uma `--senha` forte e diferente da senha deste README.

### Demonstração no Render (plano gratuito)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/francojeferson/bjjhub)

1. Clique no botão e entre no Render com a sua conta do GitHub.
2. Informe `DEMO_SENHA`, a senha das contas `professor` e `aluno`. Use 8 caracteres ou mais, sem palavra comum.
3. Informe `GROQ_API_KEY`, se quiser os 2 serviços da Groq.
4. Clique em **Apply** e aguarde a publicação.

Use essa publicação só para demonstração. O serviço dorme depois de 15 minutos sem acesso, e o primeiro acesso seguinte demora cerca de 1 minuto. Ao dormir, o serviço apaga o banco e recria os dados fictícios. Os vídeos não vão para o servidor.

## Mais

- [App no ar, para demonstração](https://bjjhub.onrender.com)
- [Apresentação e demonstração](https://francojeferson.github.io/bjjhub/)
- [Arquitetura](docs/arquitetura.md)
