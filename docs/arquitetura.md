# Arquitetura

Um projeto Django com 4 apps, um banco SQLite e páginas geradas pelo servidor.

```mermaid
flowchart LR
    N[Navegador] --> T[Telas]
    C[Cliente da API] --> A[API v1]
    T --> S[Serviços e regras]
    A --> S
    S --> B[(SQLite)]
    S --> M[Modelo KNN]
    S --> G[Groq]
    S --> F[IBJJF e CBJJ]
```

As telas e a API chamam as mesmas funções. Cada regra existe em um único lugar.

| App | Conteúdo |
| --- | --- |
| `academia` | Membros, check-in, diário, graduação e vídeos. As regras puras ficam em `regras.py` |
| `consulta` | Consulta ao vivo (`fontes.py`) e rankings (`ranking.py`) |
| `ia` | Modelo de evasão (`evasao.py`) e serviços da Groq (`llm.py`) |
| `api` | Serializers, permissões e endpoints |

## Dados

| Modelo | Papel |
| --- | --- |
| `Academia` | Equipe, local do check-in e registro oficial |
| `Turma` | Dia, horário e vagas. O check-in liga a entrada à turma |
| `Aula`, `Reserva` | Aula liberada numa data e o lugar de cada aluno. A ordem de chegada define a fila |
| `Pagamento` | Mensalidade recebida, registrada à mão |
| `Graduacao` | Faixa ou grau recebido, gravado quando o membro muda |
| `Cota` (app `consulta`) | Consultas à IBJJF e à CBJJ de cada usuário no mês |
| `Membro` | Aluno ou professor, com faixa e conta opcional |
| `Entrada` | Check-in. Uma entrada liberada é a presença do dia |
| `Treino`, `RegistroExercicio` | Diário de treino |
| `Conteudo` | Catálogo de vídeos |
| `Amostra` | Base fictícia do modelo de evasão |

## Segurança

- A API exige JWT e responde apenas JSON. As telas exigem login.
- Cada consulta ao banco filtra pela academia do usuário. Um registro de outra academia responde 404.
- O login bloqueia a dupla usuário e IP depois de 5 senhas erradas (`django-axes`).
- A API limita requisições por usuário: 120 por minuto, 20 na consulta e 10 nos serviços de IA.
- Cada aluno faz 10 consultas à IBJJF e à CBJJ por mês, e o professor faz 30, na tela e na API.
- Os botões de IA das telas dividem o limite por minuto da API.
- O check-in grava a distância, e não as coordenadas do aluno.
- Excluir um membro exclui a conta de acesso e as fotos.
- A foto é regravada sem metadados. Apenas o aluno e o professor da academia podem abrir a foto.
- O vídeo é servido pelo número do registro, sempre dentro da pasta configurada.
- A resposta da Groq passa por um serializer antes de qualquer uso. O app não grava nada sem confirmação.
- Os segredos ficam no `.env`, que o Git ignora.

## Logs

A API registra uma linha por requisição: método, caminho, situação e número do usuário. O log nunca recebe corpo, token, senha, texto de treino ou dado pessoal.

## Versionamento

A API tem a versão no caminho, `/api/v1/`. O código segue Conventional Commits, com uma branch por entrega.

## Limites conhecidos

- A localização informada pelo celular pode ser falsificada. A regra reduz a fraude e não a elimina.
- O modelo de evasão aprende com dados fictícios.
- A IBJJF e a CBJJ podem mudar os endereços sem aviso. Nesse caso, a tela mostra INDISPONÍVEL.
- As regras de graduação não incluem as exceções para campeões mundiais nem as faixas coral e vermelha.
