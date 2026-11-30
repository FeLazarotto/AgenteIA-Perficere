# AgenteIA-Perficere

Projeto composto por duas APIs que trabalham em conjunto para apoiar operações de atendimento de uma plataforma SaaS B2B:

1. **API SaaS B2B (serviço base):** mantém os dados de empresas, assinaturas, créditos de API e auditoria em PostgreSQL.
2. **API do Agente Perficere:** recebe instruções em linguagem natural, consulta o serviço base e, quando autorizado pelas regras de negócio, solicita a inclusão de créditos.

O fluxo do agente é implementado com LangChain e LangGraph; o modelo é acessado pela Groq. A imagem do grafo e os detalhes da implementação estão no README do agente.

## Componentes

| Componente | Responsabilidade | Endereço local |
| --- | --- | --- |
| API SaaS B2B (`api-saas/`) | Cadastro e consulta de empresas e assinaturas, inclusão de créditos e trilha de auditoria. Usa PostgreSQL. | `http://localhost:8002` |
| API do Agente (`agent-saas/`) | Interpreta solicitações, coordena ferramentas e valida regras antes de operações como inclusão de créditos. | `http://localhost:8000` |

### Fluxo resumido

```text
Analista
  -> API do Agente
  -> busca empresa e consulta assinatura na API SaaS B2B
  -> valida regras de negócio
  -> se permitido, solicita inclusão de créditos
  -> retorna o resultado ao analista
```

O agente permite inclusão de 1 a 3.000 créditos por operação e somente em assinaturas ativas. A inclusão altera dados no serviço base; use ambiente e dados de teste para experimentação.

## Pré-requisitos

- Python 3.12 ou superior
- [`uv`](https://docs.astral.sh/uv/)
- Docker Engine e Docker Compose
- Chave de API da Groq

## Iniciar o projeto localmente

Os comandos abaixo são para PowerShell e devem ser executados a partir da raiz do repositório.

### 1. Configurar o agente

```powershell
cd .\agent-saas
Copy-Item .env.example .env
```

Edite `agent-saas/.env` e preencha `GROQ_API_KEY`. Confira também as configurações do modelo e da URL da API base:

```dotenv
GROQ_API_KEY=sua_chave
LLM_MODEL=openai/gpt-oss-120b
SaaS_B2B_BASE_URL=http://localhost:8002
AGENT_MAX_ITERATIONS=10
```

Mantenha a chave privada e não versione o arquivo `.env`.

### 2. Iniciar a API SaaS B2B e o banco

Em um terminal:

```powershell
cd .\api-saas
docker compose up -d --build
```

A API base ficará disponível em `http://localhost:8002`; o PostgreSQL é publicado na porta `5434`. Para acompanhar a inicialização:

```powershell
docker compose logs -f api
```

### 3. Instalar dependências e iniciar a API do Agente

Em outro terminal, a partir da raiz do repositório:

```powershell
cd .\agent-saas
uv sync
uv run --env-file .env uvicorn api.server:app --reload --port 8000
```

### 4. Verificar e usar

- Agente: `http://localhost:8000`
- Documentação interativa do agente: `http://localhost:8000/docs`
- Saúde do agente: `http://localhost:8000/health`
- Documentação interativa da API base: `http://localhost:8002/docs`
- Saúde da API base: `http://localhost:8002/health`

Exemplo de solicitação ao agente:

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri http://localhost:8000/agent/executar `
  -ContentType "application/json" `
  -Body '{"instrucao":"Consulte o saldo da Logística Sul."}'
```

Para solicitar inclusão de créditos, seja explícito sobre a empresa, a quantidade e o motivo. A API retorna o parecer do agente, o status da operação e os dados operacionais disponíveis.

## Documentação por API

Cada componente tem um README próprio com instruções detalhadas de configuração, execução, endpoints e manutenção:

- [README da API do Agente Perficere](./agent-saas/README.md) — fluxo LangGraph, variáveis de ambiente, execução local, endpoint do agente e cenários manuais.
- [README da API SaaS B2B](./api-saas/README.md) — serviço base, Docker Compose, banco de dados, dados iniciais, endpoints e comandos de manutenção.

Consulte esses documentos para detalhes específicos de cada API. O script `agent-saas/testes_agente.py` executa cenários de integração e inclui uma operação que pode adicionar créditos; veja o README do agente antes de executá-lo.
