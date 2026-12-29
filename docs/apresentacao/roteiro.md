# Roteiro do vídeo, até 10 minutos

Público: a equipe técnica de uma instituição. Os [slides](slides.md) acompanham os blocos.

## Antes de gravar

1. Siga o README até o passo 7, com a `GROQ_API_KEY` preenchida.
2. Abra 3 abas: o app com `professor`, o Swagger e o terminal com o log do servidor.
3. Teste os 3 serviços de IA uma vez.

## Blocos

| Tempo | Assunto | O que mostrar |
| --- | --- | --- |
| 0:00 a 1:00 | O problema e as 3 perguntas | Slides 1 e 2 |
| 1:00 a 2:00 | Arquitetura | Slide 3 |
| 2:00 a 3:00 | Autenticação e versionamento | No Swagger: chamada sem token (401), obter o token, **Authorize** |
| 3:00 a 4:00 | IA 1, evasão | Entrada válida, entrada inválida (400) e a tela **Risco dos meus alunos** |
| 4:00 a 5:00 | IA 2, texto vira treino | Swagger com um relato. Depois, **Preencher com IA** no diário. Mostrar que nada foi gravado |
| 5:00 a 6:00 | IA 3, resumo | Swagger com um `membro`. Depois, o botão **Resumir 30 dias**, com os números ao lado do texto |
| 6:00 a 7:00 | Erros, logs e limites | Apagar a chave e ver o 503. Mostrar o log sem o texto enviado. Repetir chamadas até o 429 |
| 7:00 a 8:30 | O produto | Consulta IBJJF e CBJJ, check-in no celular, entradas do dia, diário com gráfico |
| 8:30 a 9:30 | Qualidade | `uv run python manage.py test` e `uv run ruff check .` |
| 9:30 a 10:00 | Limites e próximos passos | Slide 6 |

## Parte extra da disciplina de Django, no Orange

1. Baixe o CSV em **IA**, **Baixar CSV de exemplo**.
2. No Orange, abra o widget **File** e selecione o CSV.
3. No widget **File**, defina `evadiu` como **target** e como **categorical**.
4. Ligue **File** a **Test and Score**.
5. Ligue o widget **kNN** a **Test and Score**.
6. Ligue **Test and Score** a **Confusion Matrix** e a **ROC Analysis**.
7. Compare as métricas com as telas do BJJHub.
