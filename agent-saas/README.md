# Agente SaaS Perficere

Agente operacional que recebe solicitações em linguagem natural para consultar empresas, assinaturas e quando permitido, incluir créditos de API. O fluxo é implementado com LangChain e LangGraph e usa a API SaaS B2B como serviço de dados.

## Como funciona

Para cada solicitação, o agente:

1. Busca a empresa pelo nome informado.
2. Se houver uma única correspondência, consulta a assinatura e o saldo de créditos.
3. Se a solicitação pedir créditos, valida se a assinatura está ativa e se a quantidade é de 1 a 3.000 créditos.
4. Inclui os créditos quando as validações permitem; caso contrário, explica a recusa.

O agente não deve alterar planos, cancelar contratos, excluir cadastros, alterar CNPJs ou realizar estornos. A inclusão de créditos altera dados na API SaaS B2B e deve ser usada com cuidado, principalmente em ambientes reais.

## Grafo de execução

A imagem abaixo mostra os nós e caminhos do grafo LangGraph:

![Grafo de execução do agente Perficere](./grafo_perficere.png)

O fluxo começa em `reasoning`, que decide se precisa acionar ferramentas ou se já pode gerar a resposta final. Chamadas de ferramenta passam por `validate_rules`: se forem válidas, seguem para `execute_tools` e retornam ao raciocínio; se houver violação de regra, voltam ao raciocínio sem executar a operação bloqueada. Quando não há ferramentas a executar, o fluxo passa por `final_response` e termina.

## Estrutura

```text
agent-saas/
├── agent/
│   ├── graph.py         # Grafo LangGraph, regras e fluxo de execução
│   ├── prompts.py       # Instruções e escopo do agente
│   ├── state.py         # Estado compartilhado pelo grafo
│   └── tools.py         # Integração HTTP com a API SaaS B2B
├── api/
│   └── server.py        # API REST do agente (FastAPI)
├── testes_agente.py     # Cenários manuais de integração
├── pyproject.toml       # Dependências e versão mínima do Python
└── uv.lock              # Versões resolvidas das dependências
```

## Pré-requisitos

- Python 3.12 ou superior
- [`uv`](https://docs.astral.sh/uv/)
- Chave de API da Groq
- API SaaS B2B em execução e acessível pelo agente (por padrão, em `http://localhost:8002`)

Para executar a API SaaS B2B localmente, consulte o [README do serviço](../api-saas/README.md).

## Configuração

No PowerShell, a partir da raiz do repositório:

```powershell
cd .\agent-saas
Copy-Item .env.example .env
```

Edite o arquivo `.env` e informe sua chave da Groq:

```dotenv
GROQ_API_KEY=sua_chave
LLM_MODEL=openai/gpt-oss-120b
SaaS_B2B_BASE_URL=http://localhost:8002
AGENT_MAX_ITERATIONS=10
```

Não compartilhe nem versione o arquivo `.env`. As variáveis são:

| Variável | Descrição | Padrão |
| --- | --- | --- |
| `GROQ_API_KEY` | Chave necessária para acessar o modelo na Groq. | Sem valor |
| `LLM_MODEL` | Identificador do modelo usado pelo agente. | `openai/gpt-oss-120b` |
| `SaaS_B2B_BASE_URL` | URL base da API SaaS B2B. | `http://localhost:8002` |
| `AGENT_MAX_ITERATIONS` | Limite de iterações do agente. | `10` |

Instale as dependências na pasta `agent-saas`:

```powershell
uv sync
```

## Executar localmente

### 1. Iniciar a API SaaS B2B

Em um terminal separado, a partir da pasta `agent-saas`:

```powershell
cd ..\api-saas
docker compose up -d --build
```

A API base fica disponível em `http://localhost:8002`. Verifique sua documentação e instruções no README da própria API.

### 2. Iniciar a API do agente

Em outro terminal, a partir da raiz do repositório, execute:

```powershell
cd .\agent-saas
uv run --env-file .env uvicorn api.server:app --reload --port 8000
```

- Verificação de saúde: `http://localhost:8000/health`
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

### 3. Enviar uma solicitação

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri http://localhost:8000/agent/executar `
  -ContentType "application/json" `
  -Body '{"instrucao":"Consulte o saldo da Logística Sul."}'
```

O endpoint retorna o parecer do agente, o status da operação, os dados operacionais, as ferramentas acionadas e o número de iterações.


## Regras de negócio

- A empresa precisa ser identificada sem ambiguidade antes da consulta da assinatura.
- Somente assinaturas ativas podem receber créditos.
- Cada operação pode incluir de 1 a 3.000 créditos.
- Pedidos fora do escopo permitido são recusados.
- As operações de busca e inclusão são realizadas pela API SaaS B2B configurada em `SaaS_B2B_BASE_URL`.

## API do agente

| Método | Rota | Descrição |
| --- | --- | --- |
| `GET` | `/health` | Informa o status, o modelo configurado e a URL da API SaaS B2B. |
| `POST` | `/agent/executar` | Executa uma instrução operacional em linguagem natural. |

Exemplo de corpo para `POST /agent/executar`:

```json
{
  "instrucao": "Consulte o saldo da Logística Sul."
}
```

## Solução de problemas

- **`No module named ...`**: confirme que está na pasta `agent-saas` e execute `uv sync`; rode os comandos Python com `uv run`.
- **Erro de autenticação ou modelo indisponível**: confira `GROQ_API_KEY` e `LLM_MODEL` no `.env`.
- **Erro de conexão com a API SaaS B2B**: confirme que o serviço está ativo na porta `8001` e que `SaaS_B2B_BASE_URL` aponta para a URL correta.
- **Empresa não encontrada ou ambígua**: verifique os dados cadastrados na API base e use um nome mais específico.