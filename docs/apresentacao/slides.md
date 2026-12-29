# BJJHub

API e aplicação web para academias de jiu-jítsu.
Trabalho final: Construção de APIs para Inteligência Artificial, UFG.

---

## O problema

- Qualquer pessoa pode se apresentar como faixa-preta.
- A chamada em papel não vira histórico.
- O professor percebe a evasão tarde.

---

## Arquitetura

- Django 5.2 e Django REST Framework, Python 3.14.
- Telas e API chamam os mesmos serviços.
- `scikit-learn` no servidor e um modelo de linguagem na Groq.
- Consulta ao vivo à IBJJF e à CBJJ.

---

## 3 serviços de IA

| Serviço | Técnica | Entrada | Saída |
| --- | --- | --- | --- |
| Risco de evasão | KNN com normalização | 5 medidas | classe e probabilidade |
| Texto vira treino | Extração em JSON | relato de até 500 caracteres | campos validados |
| Resumo | Geração de texto | números e notas, sem nome | até 5 frases |

---

## Requisitos básicos

- **Validação:** serializers, inclusive da resposta do modelo de linguagem.
- **Erros:** 400, 401, 403, 404, 429, 502, 503 e 504.
- **Logs:** rota, situação e usuário, sem dados pessoais.
- **Segurança:** JWT, permissão por academia, limite de requisições e bloqueio de senha.
- **Versionamento:** `/api/v1/`.

---

## Limites e próximos passos

- A base de evasão é fictícia. O próximo passo é treinar com dados reais e consentidos.
- A localização do celular pode ser falsificada.
- As fontes oficiais não publicam filiação de faixas coloridas.
- A IBJJF restringe o acesso automatizado. Uso real pede autorização.
