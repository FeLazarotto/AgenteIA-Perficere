import ast
import os
from typing import Literal
from langchain_core.messages import AIMessage, SystemMessage, ToolMessage
from langchain_groq import ChatGroq
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from agent.prompts import SYSTEM_PROMPT
from agent.state import PerficereAgentState
from agent.tools import LIMITE_MAXIMO_CREDITOS_API, PERFICERE_TOOLS

MAX_ITERATIONS = int(os.getenv("AGENT_MAX_ITERATIONS", "10"))

def _get_llm(bind_tools: bool = True):
    model_name = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
    llm = ChatGroq(model=model_name, temperature=0)
    return llm.bind_tools(PERFICERE_TOOLS) if bind_tools else llm


def _extract_operational_updates(messages: list) -> dict:
    updates = {}
    for msg in messages:
        if not isinstance(msg, ToolMessage):
            continue

        text = str(msg.content)
        if text.startswith("EMPRESAS_ENCONTRADAS:"):
            empresas = ast.literal_eval(text.split(":", 1)[1].strip())
            if len(empresas) == 1:
                empresa = empresas[0]
                updates["empresa_id"] = empresa["id"]
                updates["empresa_nome"] = empresa["nome_fantasia"]
                updates["empresa_cnpj"] = empresa["cnpj"]
                updates["empresa_dominio"] = empresa["dominio_corporativo"]
        elif text.startswith("ASSINATURAS_ENCONTRADAS:"):
            assinaturas = ast.literal_eval(text.split(":", 1)[1].strip())
            if assinaturas:
                assinatura = assinaturas[0]
                updates["empresa_id"] = assinatura["empresa_id"]
                updates["assinatura_id"] = assinatura["id"]
                updates["plano_vigente"] = assinatura["plano"]
                updates["status_assinatura"] = assinatura["status"]
                updates["creditos_atual"] = assinatura["saldo_creditos_api"]
        elif text.startswith("CREDITOS_INCLUIDOS_SUCESSO:"):
            assinatura = ast.literal_eval(text.split(":", 1)[1].strip())
            updates["creditos_atual"] = assinatura["saldo_creditos_api"]
            updates["status_operacao"] = "CREDITOS_INCLUIDOS"

    return updates


# nó de raciocínio e planejamento ReAct com controle explícito de iterações
def reasoning_node(state: PerficereAgentState) -> dict:
    """Nó de raciocínio e planejamento ReAct com controle explícito de iterações."""
    iteracao_atual = state.get("iteracoes", 0) + 1
    if iteracao_atual > MAX_ITERATIONS:
        return {
            "iteracoes": iteracao_atual,
            "status_operacao": "LIMITE_ITERACOES_EXCEDIDO",
            "messages": [
                AIMessage(
                    content=(
                        f"Execução encerrada por segurança após atingir o limite máximo de {MAX_ITERATIONS} iterações. "
                        "Verifique a disponibilidade da API B2B SaaS ou reformule a solicitação."
                    )
                )
            ],
        }
    operational_updates = _extract_operational_updates(state["messages"])
    status_assinatura = operational_updates.get(
        "status_assinatura", state.get("status_assinatura")
    )
    assinatura_inativa = (
        isinstance(status_assinatura, str)
        and status_assinatura.upper() != "ATIVA"
    )

    system_prompt = SYSTEM_PROMPT
    if assinatura_inativa:
        system_prompt += (
            "\n\nA assinatura consultada está inativa. Não tente chamar ferramentas. "
            "Informe o saldo atual e explique que a inclusão de créditos foi recusada "
            "porque somente assinaturas ativas podem receber créditos."
        )

    llm = _get_llm(bind_tools=not assinatura_inativa)
    messages = [SystemMessage(content=system_prompt)] + state["messages"]
    response = llm.invoke(messages)
    return {"messages": [response], "iteracoes": iteracao_atual}

# nó de validação de regras de negócio e controle de fluxo de execução
def rule_validation_node(state: PerficereAgentState) -> dict:
    """
    Nó intermediário de validação:
    1. Sincroniza os dados estruturados retornados pelas tools anteriores no State.
    2. Bloqueia qualquer tentativa de chamada a `incluir_creditos_api` se o contrato não estiver ATIVO
       ou se os créditos ultrapassarem 3000 / forem inválidos.
    """
    updates: dict = {"violacao_regra": None}
    updates.update(_extract_operational_updates(state["messages"]))

    status_assinatura_atual = updates.get("status_assinatura", state.get("status_assinatura"))

    # 2. Valida argumentos da chamada de ferramenta solicitada pelo LLM
    last_message = state["messages"][-1]
    if isinstance(last_message, AIMessage) and last_message.tool_calls:
        bloqueios: list[ToolMessage] = []
        motivo_bloqueio = None   

        for tc in last_message.tool_calls:
            if tc["name"] == "incluir_creditos_api":
                args = tc["args"]
                qtd = int(args.get("quantidade", 0))
                updates["creditos_solicitados"] = qtd

                if qtd <= 0 or qtd > LIMITE_MAXIMO_CREDITOS_API:
                    motivo_bloqueio = (
                        f"Quantidade solicitada ({qtd} API) fora da faixa permitida (1 a {LIMITE_MAXIMO_CREDITOS_API} API)."
                    )
                elif status_assinatura_atual and status_assinatura_atual.upper() != "ATIVA":
                    motivo_bloqueio = (
                        f"O contrato encontra-se com status '{status_assinatura_atual}'. Apenas contratos ATIVOS podem receber créditos."
                    )

                if motivo_bloqueio:
                    bloqueios.append(
                        ToolMessage(
                            tool_call_id=tc["id"],
                            name=tc["name"],
                            content=f"BLOQUEIO_REGRA_NEGOCIO: {motivo_bloqueio} Não prossiga com a inclusão.",
                        )
                    )

        if bloqueios:
            updates["violacao_regra"] = motivo_bloqueio
            updates["status_operacao"] = "RECUSADO_REGRA_NEGOCIO"
            updates["messages"] = bloqueios

    return updates

tool_execution_node = ToolNode(PERFICERE_TOOLS)

def final_response_node(state: PerficereAgentState) -> dict:
    """Consolida o status final da execução antes do encerramento (END)."""
    updates = _extract_operational_updates(state["messages"])
    status_atual = state.get("status_operacao", "CONCLUIDO")
    if status_atual == "EM_PROCESSAMENTO":
        if state.get("violacao_regra"):
            status_atual = "RECUSADO_REGRA_NEGOCIO"
        else:
            status_atual = "CONCLUIDO_CONSULTA_OU_RECUSA_ESCOPO"
    updates["status_operacao"] = status_atual
    return updates

def route_after_reasoning(state: PerficereAgentState) -> Literal["validate_rules", "final_response"]:
    if state.get("iteracoes", 0) > MAX_ITERATIONS:
        return "final_response"
    last_message = state["messages"][-1]
    if isinstance(last_message, AIMessage) and last_message.tool_calls:
        return "validate_rules"
    return "final_response"

def route_after_validation(state: PerficereAgentState) -> Literal["reasoning", "execute_tools"]:
    if state.get("violacao_regra"):
        return "reasoning"
    return "execute_tools"

def build_perficere_graph():
    workflow = StateGraph(PerficereAgentState, start_node=START, end_node=END)

    workflow.add_node("reasoning", reasoning_node)
    workflow.add_node("validate_rules", rule_validation_node)
    workflow.add_node("execute_tools", tool_execution_node)
    workflow.add_node("final_response", final_response_node)

    workflow.add_edge(START, "reasoning")
    workflow.add_conditional_edges(
        "reasoning",
        route_after_reasoning,
        {
            "validate_rules": "validate_rules",
            "final_response": "final_response",
        },
    )
    workflow.add_conditional_edges(
        "validate_rules",
        route_after_validation,
        {
            "reasoning": "reasoning",
            "execute_tools": "execute_tools",
        },
    )
    workflow.add_edge("execute_tools", "reasoning")
    workflow.add_edge("final_response", END)

    return workflow.compile()