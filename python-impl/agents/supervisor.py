"""
Supervisor编排Agent — 中央协调者
负责接收用户请求，根据意图路由到对应子Agent，汇总结果返回。
采用LangGraph StateGraph实现串行编排；MemorySaver + thread_id 已配置 Checkpoint。
"""

from __future__ import annotations

from typing import Annotated, Any, NotRequired, TypedDict

from langchain_core.messages import AIMessage, BaseMessage
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from langgraph.checkpoint.memory import MemorySaver

from agents.intent_router import ErpIntentRouter
from agents.compliance_checker import ComplianceCheckerAgent
from agents.knowledge_agent import KnowledgeAgent
from agents.action_agent import ActionAgent
from agents.handoff_agent import HandoffAgent
from config.logging_config import get_logger
from memory.working_memory import WorkingMemory
from memory.short_term import ShortTermMemory
from memory.long_term import LongTermMemory
from mcp.mcp_server import MCPToolServer
from tracing.otel_config import trace_agent_call

log = get_logger(__name__)


# ─── 状态定义 ───

class AgentState(TypedDict):
    """Supervisor编排的全局状态"""
    messages: Annotated[list[BaseMessage], add_messages]
    user_id: str
    session_id: str
    intent: str
    sub_results: dict[str, Any]
    compliance_passed: bool
    final_response: str
    current_agent: str
    retry_count: int
    needs_clarification: bool
    citations: NotRequired[list[dict]]
    knowledge_version: NotRequired[str | None]
    answer_mode: NotRequired[str]
    knowledge_context: NotRequired[dict | None]
    route: NotRequired[str]
    entities: NotRequired[dict[str, str]]
    handoff: NotRequired[dict | None]


# ─── Supervisor节点 ───

class SupervisorNode:
    """Supervisor决策节点"""

    def __init__(
        self,
        llm: Any,
        working_memory: WorkingMemory,
        short_term_memory: ShortTermMemory | None = None,
        mcp_server: MCPToolServer | None = None,
    ):
        self.llm = llm
        self.working_memory = working_memory
        self.short_term_memory = short_term_memory
        self.mcp_server = mcp_server

    @trace_agent_call("supervisor")
    async def route_decision(self, state: AgentState) -> AgentState:
        """Supervisor 入口：读取工作记忆，注入 sub_results 供下游消费"""
        session_id = state.get("session_id", "default")
        ctx = self.working_memory.get_context(session_id)

        log.info(
            "supervisor.route",
            session_id=session_id,
            turn_count=ctx.get("turn_count", 0),
            last_intent=ctx.get("last_intent"),
        )

        if self.short_term_memory is not None:
            dialog = await self.short_term_memory.get_context_window(session_id, max_tokens=2000)
            if dialog:
                ctx["dialog_context"] = dialog
                self.working_memory.update(session_id, ctx)

        return {
            **state,
            "current_agent": "supervisor",
            "needs_clarification": False,
            "sub_results": {
                **state.get("sub_results", {}),
                "_wm_context": {
                    "last_intent": ctx.get("last_intent"),
                    "accumulated_entities": ctx.get("accumulated_entities", {}),
                    "turn_count": ctx.get("turn_count", 0),
                },
            },
        }

    async def _create_escalation_ticket(self, state: AgentState) -> str:
        """合规失败时通过 MCP 创建转人工工单"""
        if self.mcp_server is None:
            return ""
        session_id = state.get("session_id", "unknown")
        result = await self.mcp_server.call_tool(
            "ticket_create",
            {
                "title": "合规审查转人工",
                "description": f"session_id={session_id}, compliance_failed=true",
                "priority": "high",
                "category": "compliance_escalation",
            },
        )
        if result.success and isinstance(result.result, dict):
            return result.result.get("ticket_id", "")
        return ""

    @trace_agent_call("supervisor_synthesize")
    async def synthesize_response(self, state: AgentState) -> AgentState:
        """汇总子Agent结果，生成最终回复"""
        if state.get("needs_clarification") and state.get("final_response"):
            log.info(
                "supervisor.clarify",
                session_id=state.get("session_id"),
                reason="low_confidence",
            )
            final_response = state["final_response"]
        elif not state.get("compliance_passed", True):
            ticket_id = "" if state.get("knowledge_version") else await self._create_escalation_ticket(state)
            log.warning(
                "supervisor.compliance_failed_escalation",
                session_id=state.get("session_id"),
                ticket_id=ticket_id,
            )
            base = (
                "抱歉，您的请求涉及敏感内容，已转交人工客服处理。"
            )
            if ticket_id:
                final_response = f"{base}工单编号：{ticket_id}，请留意后续通知。"
            else:
                final_response = "这条回复需要人工核实。需要协助时，可发送「转人工」。"
        else:
            sub_results = state.get("sub_results", {})
            result_parts = []
            skip_keys = {"intent_router", "compliance", "_wm_context"}
            for agent_name, result in sub_results.items():
                if agent_name in skip_keys:
                    continue
                if isinstance(result, str) and result:
                    result_parts.append(result)
            final_response = (
                "\n\n".join(result_parts)
                if result_parts
                else "抱歉，暂时无法处理您的请求，请稍后重试。"
            )

            log.info(
                "supervisor.synthesize",
                session_id=state.get("session_id"),
                agents_used=[k for k in sub_results if k not in skip_keys],
            )

        return {
            **state,
            "final_response": final_response,
            "messages": [AIMessage(content=final_response)],
        }


# ─── 构建Graph ───

def _create_knowledge_graph(
    *,
    llm: Any,
    working_memory: WorkingMemory,
    short_term_memory: ShortTermMemory | None,
    knowledge_library: Any,
    mcp_server: MCPToolServer | None,
    enable_checkpointing: bool,
):
    """知识库模式的 ERP 编排：路由 → 知识/数据/转人工/拒绝 → 合规 → 汇总。"""
    supervisor = SupervisorNode(llm, working_memory, short_term_memory, mcp_server)
    erp_router = ErpIntentRouter()
    knowledge_agent = KnowledgeAgent(knowledge_library)
    action_agent = ActionAgent()
    handoff_agent = HandoffAgent()
    compliance_agent = ComplianceCheckerAgent(llm)

    async def intent_router_node(state: AgentState) -> AgentState:
        updated = await erp_router.process(state)
        session_id = updated.get("session_id", "default")
        ctx = supervisor.working_memory.get_context(session_id)
        accumulated = dict(ctx.get("accumulated_entities", {}))
        accumulated.update(updated.get("entities") or {})
        turn = ctx.get("turn_count", 0) + 1
        supervisor.working_memory.update(session_id, {
            "last_intent": updated.get("intent", "knowledge_rag"),
            "accumulated_entities": accumulated,
            "turn_count": turn,
        })
        return {
            **updated,
            "needs_clarification": False,
            "sub_results": {
                **updated.get("sub_results", {}),
                "_wm_context": {
                    "last_intent": updated.get("intent", "knowledge_rag"),
                    "accumulated_entities": accumulated,
                    "turn_count": turn,
                },
            },
        }

    async def unsafe_response(state: AgentState) -> AgentState:
        answer = (
            "这个请求涉及账号凭据或他人数据，我不能提供或协助。"
            "如果是你自己的账号问题，可以在吉客云「账号与权限」中处理，或回复「转人工」由客服核实。"
        )
        return {
            **state,
            "sub_results": {**state.get("sub_results", {}), "unsafe_response": answer},
            "answer_mode": "policy",
            "citations": [],
            "knowledge_version": None,
        }

    def route_erp(state: AgentState) -> str:
        intent = state.get("intent", "knowledge_rag")
        return intent if intent in {"knowledge_rag", "action_agent", "ticket_handler", "unsafe_response"} else "knowledge_rag"

    graph = StateGraph(AgentState)
    graph.add_node("supervisor_route", supervisor.route_decision)
    graph.add_node("intent_router", intent_router_node)
    graph.add_node("knowledge_rag", knowledge_agent.retrieve)
    graph.add_node("reply_agent", knowledge_agent.compose)
    graph.add_node("action_agent", action_agent.respond)
    graph.add_node("ticket_handler", handoff_agent.handoff)
    graph.add_node("unsafe_response", unsafe_response)
    graph.add_node("compliance_check", compliance_agent.process)
    graph.add_node("synthesize", supervisor.synthesize_response)

    graph.set_entry_point("supervisor_route")
    graph.add_edge("supervisor_route", "intent_router")
    graph.add_conditional_edges("intent_router", route_erp, {
        "knowledge_rag": "knowledge_rag",
        "action_agent": "action_agent",
        "ticket_handler": "ticket_handler",
        "unsafe_response": "unsafe_response",
    })
    graph.add_edge("knowledge_rag", "reply_agent")
    graph.add_edge("reply_agent", "compliance_check")
    graph.add_edge("action_agent", "compliance_check")
    graph.add_edge("ticket_handler", "compliance_check")
    graph.add_edge("unsafe_response", "compliance_check")
    graph.add_edge("compliance_check", "synthesize")
    graph.add_edge("synthesize", END)

    return graph.compile(checkpointer=MemorySaver() if enable_checkpointing else None)


def create_supervisor_graph(
    llm: Any | None = None,
    working_memory: WorkingMemory | None = None,
    short_term_memory: ShortTermMemory | None = None,
    long_term_memory: LongTermMemory | None = None,
    mcp_server: MCPToolServer | None = None,
    enable_checkpointing: bool = True,
    ticket_repository: Any | None = None,
    knowledge_library: Any | None = None,
) -> StateGraph:
    """构建 ERP 客服 Graph。

    生产链路必须有知识库；旧版 Agent 分支已移除。
    """
    if llm is None:
        # 热更新代理：每次调用读取 RuntimeSettings（模型/温度/token/超时/备用模型）
        from agents.llm import get_runtime_llm
        llm = get_runtime_llm()
    if working_memory is None:
        working_memory = WorkingMemory()
    if knowledge_library is None:
        raise ValueError("create_supervisor_graph 需要 knowledge_library；旧版 Agent 已移除")

    return _create_knowledge_graph(
        llm=llm,
        working_memory=working_memory,
        short_term_memory=short_term_memory,
        knowledge_library=knowledge_library,
        mcp_server=mcp_server,
        enable_checkpointing=enable_checkpointing,
    )
