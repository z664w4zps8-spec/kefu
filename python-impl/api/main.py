"""
FastAPI入口 — REST API（/api/chat 等）+ SSE 流式对话
"""

from __future__ import annotations

# 必须最先执行：规避 FAISS / OpenMP 冲突
import runtime_bootstrap  # noqa: F401

import asyncio
import json
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Depends, Request, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from slowapi.errors import RateLimitExceeded
from pydantic import BaseModel, Field

load_dotenv()

from api.auth import user_store, Role, create_access_token
from api.dependencies import get_current_user, require_admin, require_agent, UserInfo
from api.rate_limit import limiter, rate_limit_exceeded_handler, rate_limit_exempt
from api.audit import AuditMiddleware
from api.metrics import setup_prometheus_instrumentation
from api.jackyun_knowledge import KnowledgeLibrary
from api.knowledge import router as kb_router
from api.tenant import TenantMiddleware
from api.logging_middleware import RequestLoggingMiddleware
from api.response import ok, register_exception_handlers
from config.logging_config import configure_logging, get_logger
from config.settings import RuntimeSettings
from api.experiment import router as experiment_router
from api.session_replay import (
    router as replay_router,
    record_agent_start,
    record_agent_end,
    record_response,
    record_error,
    record_message_received,
    record_compliance_check,
    flush_replay,
)
from api.multimodal import router as multimodal_router
from api.admin import router as admin_router

# SSE 仅暴露业务 Graph 节点，过滤 LangGraph 内部 chain
_SSE_AGENT_NODES = frozenset({
    "supervisor_route",
    "intent_router",
    "knowledge_rag",
    "reply_agent",
    "action_agent",
    "ticket_handler",
    "unsafe_response",
    "compliance_check",
    "synthesize",
})

from agents.supervisor import create_supervisor_graph
from memory.working_memory import WorkingMemory
from memory.short_term import ShortTermMemory
from mcp.mcp_server import MCPToolServer, create_default_tools
from mcp.tools.knowledge_tool import set_knowledge_library
from tracing.otel_config import init_tracer, AgentMetrics, set_agent_metrics
from tracing.langsmith_tracing import init_langsmith, get_run_config
from db.session import init_db, close_db
from evaluation.experiment import ab_test

log = get_logger(__name__)

VERSION = "1.1.1"
working_memory = WorkingMemory()
short_term_memory = ShortTermMemory(redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"))
mcp_server = create_default_tools(MCPToolServer())
metrics = AgentMetrics()
graph = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    global graph

    # ── 第一步：初始化日志（后续所有模块才能 log）──
    configure_logging()
    log.info("app.startup", version=VERSION)

    init_tracer(
        service_name=os.getenv("OTEL_SERVICE_NAME", "smart-cs-multi-agent"),
        otlp_endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"),
    )
    init_langsmith()
    set_agent_metrics(metrics)

    # 初始化数据库
    await init_db(os.getenv("DATABASE_URL"))

    state_dir = Path(os.getenv("JACKYUN_STATE_DIR") or "./data/jackyun")
    model_dir = os.getenv("JACKYUN_MODEL_DIR")
    library = await asyncio.to_thread(KnowledgeLibrary, state_dir, Path(model_dir) if model_dir else None)
    app.state.knowledge = library
    set_knowledge_library(library)
    graph = create_supervisor_graph(
        working_memory=working_memory,
        short_term_memory=short_term_memory,
        mcp_server=mcp_server,
        enable_checkpointing=False,
        knowledge_library=library,
    )

    from config.settings import register_settings_hook, RuntimeSettings

    def _on_settings_updated(applied: dict):
        if "REDIS_URL" in applied and applied["REDIS_URL"]:
            short_term_memory.apply_redis_url(applied["REDIS_URL"])
        if "SESSION_TTL" in applied:
            try:
                short_term_memory.ttl_seconds = max(60, int(applied["SESSION_TTL"]))
            except ValueError:
                pass
        if "MAX_MESSAGES_PER_SESSION" in applied:
            try:
                short_term_memory.max_turns = max(2, int(applied["MAX_MESSAGES_PER_SESSION"]))
            except ValueError:
                pass
        if "LOG_LEVEL" in applied:
            import logging
            level = getattr(logging, str(applied["LOG_LEVEL"]).upper(), logging.INFO)
            logging.getLogger().setLevel(level)
        log.info("settings.applied_runtime", keys=list(applied.keys()))

    register_settings_hook(_on_settings_updated)
    # 启动时用当前设置对齐内存默认值
    _on_settings_updated({
        "REDIS_URL": RuntimeSettings.get("REDIS_URL"),
        "SESSION_TTL": RuntimeSettings.get("SESSION_TTL"),
        "MAX_MESSAGES_PER_SESSION": RuntimeSettings.get("MAX_MESSAGES_PER_SESSION"),
    })

    log.info("app.graph_initialized", agents=["supervisor", "intent_router", "knowledge_rag", "ticket_handler", "compliance_checker"])

    try:
        yield
    finally:
        graph = None
        set_knowledge_library(None)
        app.state.knowledge = None
        log.info("app.shutdown")
        await close_db()


try:
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    _HAS_FASTAPI_OTEL = True
except ImportError:
    _HAS_FASTAPI_OTEL = False

app = FastAPI(
    title="客服助手",
    description="售前问答、知识库和客服工单",
    version=VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(AuditMiddleware)
app.add_middleware(TenantMiddleware)
app.add_middleware(RequestLoggingMiddleware)

if _HAS_FASTAPI_OTEL:
    FastAPIInstrumentor.instrument_app(app)

# 限流
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

# 统一错误响应 {code, message, data}
register_exception_handlers(app)

# Prometheus 指标
setup_prometheus_instrumentation(app)

# 知识库路由
app.include_router(kb_router)

# 实验管理路由
app.include_router(experiment_router)

# 会话回放路由
app.include_router(replay_router, dependencies=[Depends(require_agent)])

# 多模态路由
app.include_router(multimodal_router, dependencies=[Depends(get_current_user)])

# 管理配置路由
app.include_router(admin_router)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=80)


async def _owned_session(session_id: str, user_id: str) -> None:
    meta = await short_term_memory.get_session_meta(session_id)
    if not meta or meta.get("user_id") != user_id:
        raise HTTPException(status_code=404, detail="会话不存在")


async def _start_turn(message: str, session_id: str | None, user_id: str) -> str:
    if not message.strip():
        raise HTTPException(status_code=400, detail="请输入问题")
    if session_id:
        await _owned_session(session_id, user_id)
    else:
        session_id = str(uuid.uuid4())
    await short_term_memory.add_message(session_id, "user", message)
    await short_term_memory.upsert_session(session_id, user_id=user_id, last_message=message[:120])
    return session_id


def _chat_sources(result: dict) -> dict:
    metadata = {}
    if "answer_mode" in result:
        metadata["answer_mode"] = result["answer_mode"] if result.get("compliance_passed", True) else "policy"
    if result.get("compliance_passed", True) and result.get("knowledge_version"):
        metadata.update(citations=result.get("citations", []), knowledge_version=result["knowledge_version"])
    return metadata


def _apply_chat_experiment(answer, intent, user_id, session_id, duration_ms, compliance_passed):
    # 实验仍记录分流和指标，吉客云有依据的答复不能被实验文案增补。
    variant, experiment = ab_test.apply_to_chat(
        user_id=user_id, session_id=session_id, response_text=answer,
        duration_ms=duration_ms, success=compliance_passed,
    )
    return (answer if intent in {"knowledge_rag", "action_agent", "ticket_handler", "unsafe_response"} or not compliance_passed else variant), experiment


def _build_chat_messages(history: list[dict], fallback_message: str) -> list:
    from langchain_core.messages import HumanMessage, AIMessage
    messages: list = []
    for msg in history:
        if msg["role"] == "user":
            messages.append(HumanMessage(content=msg["content"]))
        elif msg["role"] == "assistant":
            messages.append(AIMessage(content=msg["content"]))
    if not messages:
        messages = [HumanMessage(content=fallback_message)]
    return messages


def _initial_agent_state(messages: list, user_id: str, session_id: str) -> dict:
    return {
        "messages": messages,
        "user_id": user_id,
        "session_id": session_id,
        "intent": "",
        "sub_results": {},
        "compliance_passed": True,
        "final_response": "",
        "current_agent": "",
        "retry_count": 0,
        "needs_clarification": False,
    }


async def _persist_wm_snapshot(session_id: str) -> None:
    wm_export = working_memory.export_for_persistence(session_id)
    wm_ctx = wm_export.get("context", {})
    if not wm_ctx:
        return
    persist_data = {
        "last_intent": wm_ctx.get("last_intent"),
        "accumulated_entities": wm_ctx.get("accumulated_entities", {}),
        "turn_count": wm_ctx.get("turn_count", 0),
    }
    await short_term_memory.add_message(
        session_id, "system",
        f"[wm_snapshot]{json.dumps(persist_data, ensure_ascii=False)}",
    )


def _chunk_text(text: str, size: int = 16):
    if not text:
        return
    for i in range(0, len(text), size):
        yield text[i:i + size]


@app.post("/api/chat")
@limiter.limit("30/minute", exempt_when=rate_limit_exempt)
async def chat(
    request: Request, body: ChatRequest, response: Response,
    user: UserInfo = Depends(get_current_user),
):
    """主聊天接口（限流 30次/分钟）"""
    if graph is None:
        raise HTTPException(status_code=503, detail="系统初始化中")

    user_id = user.user_id
    session_id = await _start_turn(body.message, body.session_id, user_id)
    response.headers["X-Session-Id"] = session_id
    log.info("chat.request_received", session_id=session_id, message_len=len(body.message), user_id=user_id)

    record_message_received(session_id, body.message, user_id, persist=False)
    record_agent_start(session_id, "supervisor", {"message": body.message[:200]}, persist=False)

    history = await short_term_memory.get_history(session_id)
    messages = _build_chat_messages(history, body.message)
    initial_state = _initial_agent_state(messages, user_id, session_id)
    config = get_run_config({"configurable": {"thread_id": session_id}})

    start_time = time.time()
    try:
        result = await graph.ainvoke(initial_state, config=config)
    except Exception as e:
        duration_ms = (time.time() - start_time) * 1000
        metrics.record_request(duration_ms, success=False)
        log.error("chat.handler_error", session_id=session_id, error=str(e))
        record_error(session_id, str(e), persist=False)
        flush_replay()
        try:
            from api.notify import send_alert, maybe_alert_on_metrics
            await send_alert("chat_error", {"session_id": session_id, "error": str(e)[:200]})
            await maybe_alert_on_metrics(metrics)
        except Exception:
            pass
        raise HTTPException(status_code=500, detail="暂时无法处理，请稍后重试")

    duration_ms = (time.time() - start_time) * 1000
    metrics.record_request(duration_ms, success=True)
    final_response = result.get("final_response", "系统处理异常，请稍后重试")
    intent = result.get("intent", "unknown")
    compliance_passed = result.get("compliance_passed", True)
    record_compliance_check(
        session_id,
        bool(compliance_passed),
        {"intent": intent},
        persist=False,
    )
    sources = _chat_sources(result)
    final_response, experiment = _apply_chat_experiment(
        final_response, intent, user_id, session_id, duration_ms, compliance_passed,
    )

    log.info(
        "chat.response_sent",
        session_id=session_id,
        intent=intent,
        compliance_passed=compliance_passed,
        duration_ms=round(duration_ms, 2),
    )

    record_agent_end(session_id, "supervisor", {"intent": intent}, duration_ms, persist=False)
    record_response(session_id, final_response, intent, persist=False)
    flush_replay()
    await _persist_wm_snapshot(session_id)
    await short_term_memory.add_message(session_id, "assistant", final_response, metadata=sources)
    await short_term_memory.upsert_session(
        session_id, user_id=user_id, last_message=final_response[:120],
    )

    payload = {
        "response": final_response,
        "session_id": session_id,
        "intent": intent,
        "compliance_passed": compliance_passed,
        **sources,
    }
    if experiment:
        payload["experiment"] = experiment
    return ok(payload)

# ─── SSE 流式聊天 ───

class SSEEvent(BaseModel):
    """SSE 事件格式"""
    event: str
    data: dict


def _sse_format(event: str, data: dict) -> str:
    """格式化为 SSE 协议文本"""
    import json
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/api/chat/stream")
@limiter.limit("20/minute", exempt_when=rate_limit_exempt)
async def chat_stream(request: Request, body: ChatRequest, user: UserInfo = Depends(get_current_user)):
    """推送 Agent 进度，仅在检查完成后发送答复与引用。"""
    if graph is None:
        raise HTTPException(status_code=503, detail="系统初始化中")

    user_id = user.user_id
    session_id = await _start_turn(body.message, body.session_id, user_id)
    record_message_received(session_id, body.message, user_id, persist=False)
    record_agent_start(session_id, "supervisor", {"message": body.message[:200]}, persist=False)
    history = await short_term_memory.get_history(session_id)
    initial_state = _initial_agent_state(_build_chat_messages(history, body.message), user_id, session_id)
    config = get_run_config({"configurable": {"thread_id": session_id}})

    async def event_generator():
        yield _sse_format("session", {"session_id": session_id})
        start_ts = time.time()
        agent_started_at: dict[str, float] = {}
        result = {}

        try:
            async for event in graph.astream_events(initial_state, config=config, version="v2"):
                kind = event.get("event", "")
                name = event.get("name", "")
                if name not in _SSE_AGENT_NODES:
                    continue
                if kind == "on_chain_start":
                    agent_started_at[name] = time.time()
                    record_agent_start(session_id, name, {}, persist=False)
                    yield _sse_format("agent_start", {"agent": name, "agent_name": name})
                elif kind == "on_chain_end":
                    output = event.get("data", {}).get("output")
                    elapsed = (time.time() - agent_started_at.get(name, time.time())) * 1000
                    record_agent_end(session_id, name, {}, elapsed, persist=False)
                    yield _sse_format("agent_end", {
                        "agent": name,
                        "agent_name": name,
                        "duration_ms": max(0, round(elapsed, 2)),
                    })
                    if name == "synthesize" and isinstance(output, dict):
                        result = output

            final_response = result.get("final_response")
            if not final_response:
                raise RuntimeError("客服流程未返回答复")
            intent = result.get("intent", "unknown")
            compliance_passed = bool(result.get("compliance_passed", True))
            total_ms = (time.time() - start_ts) * 1000
            final_response, experiment = _apply_chat_experiment(
                final_response, intent, user_id, session_id, total_ms, compliance_passed,
            )
            sources = _chat_sources(result)
            await short_term_memory.add_message(session_id, "assistant", final_response, metadata=sources)
            await _persist_wm_snapshot(session_id)
            await short_term_memory.upsert_session(
                session_id, user_id=user_id, last_message=final_response[:120],
            )
            record_compliance_check(session_id, compliance_passed, {"intent": intent}, persist=False)
            record_agent_end(session_id, "supervisor", {"intent": intent}, total_ms, persist=False)
            record_response(session_id, final_response, intent, persist=False)
            flush_replay()
            metrics.record_request(total_ms, success=True)

            for piece in _chunk_text(final_response):
                yield _sse_format("token", {"content": piece, "text": piece})
            final_payload = {
                "response": final_response,
                "session_id": session_id,
                "intent": intent,
                "compliance_passed": compliance_passed,
                **sources,
            }
            if experiment:
                final_payload["experiment"] = experiment
            yield _sse_format("final", final_payload)

        except Exception as error:
            metrics.record_request((time.time() - start_ts) * 1000, success=False)
            log.exception("chat.stream_error", session_id=session_id)
            record_error(session_id, str(error), persist=False)
            flush_replay()
            yield _sse_format("error", {"message": "暂时无法处理，请稍后重试"})

        yield _sse_format("done", {"session_id": session_id})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Session-Id": session_id,
        },
    )


@app.get("/api/runtime/info")
async def runtime_info():
    """前端展示用：当前问答服务和版本。"""
    settings = RuntimeSettings.snapshot("MODEL_NAME", "OPENAI_API_KEY")
    configured = settings["OPENAI_API_KEY"] not in {"", "local-test-placeholder"}
    return ok({
        "model_name": settings["MODEL_NAME"] if configured else "",
        "model_configured": configured,
        "status": "ready" if graph is not None else "starting",
        "version": VERSION,
    })


@app.get("/api/sessions")
async def list_chat_sessions(
    limit: int = Query(50, ge=1, le=200),
    user: UserInfo = Depends(get_current_user),
):
    """会话列表（按最近活跃）"""
    sessions = await short_term_memory.list_sessions(user_id=user.user_id, limit=limit)
    return ok({"sessions": sessions, "total": len(sessions)})


@app.delete("/api/sessions/{session_id}")
async def delete_chat_session(session_id: str, user: UserInfo = Depends(get_current_user)):
    """删除会话及其历史"""
    await _owned_session(session_id, user.user_id)
    await short_term_memory.delete_session(session_id, user_id=user.user_id)
    return ok({"session_id": session_id, "status": "deleted"})


@app.get("/api/history/{session_id}")
async def get_history(session_id: str, user: UserInfo = Depends(get_current_user)):
    """获取对话历史"""
    await _owned_session(session_id, user.user_id)
    history = await short_term_memory.get_history(session_id)
    # 过滤内部快照消息，避免污染前端展示
    visible = [m for m in history if not (
        m.get("role") == "system" and str(m.get("content", "")).startswith("[wm_snapshot]")
    )]
    return ok({
        "session_id": session_id,
        "messages": visible,
        "total": len(visible),
    })


@app.get("/api/tools", dependencies=[Depends(require_agent)])
async def list_tools(category: str | None = None):
    """MCP 工具发现接口"""
    return ok({
        "tools": mcp_server.list_tools(category=category),
        "mode": os.getenv("MCP_TOOLS_MODE", "mock"),
    })


@app.get("/api/tools/logs", dependencies=[Depends(require_agent)])
async def list_tool_logs(limit: int = 20):
    """最近工具调用日志"""
    limit = max(1, min(limit, 100))
    logs = mcp_server.get_call_log(last_n=limit)
    return ok({"logs": list(reversed(logs)), "total": len(logs)})


@app.post("/api/tools/call", dependencies=[Depends(require_agent)])
async def call_tool(request: dict):
    """MCP 工具调用接口"""
    name = request.get("name", "")
    arguments = request.get("arguments") or {}
    if not name:
        raise HTTPException(status_code=400, detail="缺少工具名称 name")
    if not isinstance(arguments, dict):
        raise HTTPException(status_code=400, detail="arguments 须为对象")

    # JSON 数字可能是 float，整型字段做一次收窄
    for key, val in list(arguments.items()):
        if isinstance(val, float) and val.is_integer():
            arguments[key] = int(val)

    result = await mcp_server.call_tool(name=name, arguments=arguments)
    return ok({
        "tool_name": result.tool_name,
        "success": result.success,
        "result": result.result,
        "error": result.error,
        "duration_ms": result.duration_ms,
        "timestamp": result.timestamp,
    })


@app.get("/api/metrics")
async def get_metrics():
    """Dashboard 指标：请求级 overview + 业务 Agent + 近期工具日志"""
    tool_logs = mcp_server.get_call_log(last_n=500)
    return ok(metrics.get_dashboard(
        registered_tools=len(mcp_server.list_tools()),
        tool_call_log=tool_logs,
    ) | {"tool_call_log": tool_logs[-20:]})


@app.get("/api/audit/logs", dependencies=[Depends(require_admin)])
async def get_audit_logs(
    limit: int = 50,
    offset: int = 0,
    user_id: str | None = None,
    action: str | None = None,
    resource: str | None = None,
):
    """查询审计日志（仅 admin）"""
    from db.repository.ticket_repository import AuditRepository
    limit = max(1, min(limit, 200))
    offset = max(0, offset)
    async for repo in AuditRepository.create():
        logs = await repo.query_recent(
            limit=limit,
            offset=offset,
            user_id=user_id,
            action=action,
            resource_contains=resource,
        )
        total = await repo.count_logs(
            user_id=user_id,
            action=action,
            resource_contains=resource,
        )
        return ok({"logs": logs, "total": total, "limit": limit, "offset": offset})
    return ok({"logs": [], "total": 0, "limit": limit, "offset": offset})

@app.delete("/api/audit/logs", dependencies=[Depends(require_admin)])
async def clear_audit_logs():
    """清空全部审计日志（仅 admin）"""
    from db.repository.ticket_repository import AuditRepository
    async for repo in AuditRepository.create():
        deleted = await repo.delete_all()
        return ok({"deleted": deleted})
    return ok({"deleted": 0})


@app.get("/health")
async def health_check(request: Request, response: Response):
    try:
        knowledge = await asyncio.to_thread(request.app.state.knowledge.health)
    except (AttributeError, OSError, ValueError, KeyError):
        response.status_code = 503
        return {"status": "unavailable", "version": VERSION}
    return {"status": "healthy", "version": VERSION, "knowledge": knowledge}


@app.get("/health/live")
async def liveness():
    """Kubernetes liveness 探针 — 进程存活即返回 200"""
    return {"status": "alive"}


@app.get("/api/health/ready", include_in_schema=False)
@app.get("/health/ready")
async def readiness(request: Request, response: Response):
    """Kubernetes readiness 探针 — 检查依赖服务连通性"""
    checks = {}
    overall = True

    # 检查数据库
    try:
        from db.session import async_session_factory
        if async_session_factory is not None:
            from sqlalchemy import text
            async with async_session_factory() as session:
                await session.execute(text("SELECT 1"))
            checks["database"] = "ok"
        else:
            checks["database"] = "not_initialized"
            overall = False
    except Exception as e:
        checks["database"] = f"error: {str(e)[:100]}"
        overall = False

    # 检查 Redis
    try:
        if short_term_memory is not None:
            # 简单 ping
            redis_client = await short_term_memory._get_redis() if hasattr(short_term_memory, '_get_redis') else None
            if redis_client:
                await redis_client.ping()
            checks["redis"] = "ok" if redis_client else "in_memory"
    except Exception as e:
        checks["redis"] = f"error: {str(e)[:100]}"
        # Redis 故障不阻塞（有 fallback）
        checks["redis_fallback"] = "active"

    # 检查 Graph
    checks["graph"] = "ok" if graph is not None else "not_ready"
    if graph is None:
        overall = False

    try:
        checks["knowledge"] = await asyncio.to_thread(request.app.state.knowledge.health)
    except (AttributeError, OSError, ValueError, KeyError):
        checks["knowledge"] = "not_ready"
        overall = False

    response.status_code = 200 if overall else 503
    return {
        "status": "ready" if overall else "not_ready",
        "checks": checks,
    }


# ─── 认证端点 ───

class LoginRequest(BaseModel):
    username: str
    password: str


@app.post("/api/auth/login")
async def login(request: LoginRequest):
    """用户登录获取 JWT"""
    user = user_store.authenticate(request.username, request.password)
    if not user:
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    token = create_access_token(user.user_id, user.role, user.username)
    return ok({
        "access_token": token,
        "token_type": "bearer",
        "user": user.to_dict(),
    })


@app.get("/api/auth/me")
async def get_me(user: UserInfo = Depends(get_current_user)):
    """获取当前用户资料（含权限与时间戳）"""
    profile = user_store.get_profile(user.user_id)
    if not profile:
        return ok(user.to_dict())
    return ok(profile)


class UpdateProfileRequest(BaseModel):
    username: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


@app.put("/api/auth/profile")
async def update_profile(request: UpdateProfileRequest, user: UserInfo = Depends(get_current_user)):
    """更新显示名称"""
    try:
        profile = user_store.update_profile(user.user_id, request.username)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return ok(profile)


@app.post("/api/auth/change-password")
async def change_password(request: ChangePasswordRequest, user: UserInfo = Depends(get_current_user)):
    """修改登录密码（校验原密码后落盘）"""
    try:
        user_store.change_password(user.user_id, request.old_password, request.new_password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return ok({"message": "密码已更新，请使用新密码登录"})


class RegisterRequest(BaseModel):
    username: str
    password: str
    display_name: str | None = None


@app.post("/api/auth/register")
async def register(request: RegisterRequest):
    """公开注册：创建普通用户并返回 JWT（与登录响应一致）"""
    try:
        user = user_store.register(
            request.username.strip(),
            request.password,
            display_name=request.display_name,
        )
    except ValueError as e:
        msg = str(e)
        status = 409 if "已存在" in msg else 400
        raise HTTPException(status_code=status, detail=msg)
    token = create_access_token(user.user_id, user.role, user.username)
    profile = user_store.get_profile(user.user_id) or user.to_dict()
    return ok({
        "access_token": token,
        "token_type": "bearer",
        "user": profile,
        "message": "注册成功",
    })


class CreateUserRequest(BaseModel):
    username: str
    password: str
    role: str = "user"


@app.post("/api/auth/users", dependencies=[Depends(require_admin)])
async def create_user(request: CreateUserRequest):
    """创建用户（仅 admin，可指定角色）"""
    try:
        role = Role(request.role)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"无效角色: {request.role}")
    try:
        new_user = user_store.create_user(request.username, request.password, role)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not new_user:
        raise HTTPException(status_code=409, detail="用户已存在")
    return ok(new_user.to_dict())


# ─── 多模态辅助函数 ───

async def _process_multimodal_chat(
    message: str,
    user_id: str,
    session_id: str | None = None,
) -> dict:
    """多模态聊天处理（语音/图片转文字后走正常流程）"""
    if graph is None:
        raise HTTPException(status_code=503, detail="系统初始化中")

    sid = await _start_turn(message, session_id, user_id)
    history = await short_term_memory.get_history(sid)
    initial_state = _initial_agent_state(_build_chat_messages(history, message), user_id, sid)

    config = get_run_config({"configurable": {"thread_id": sid}})

    try:
        result = await graph.ainvoke(initial_state, config=config)
    except Exception as e:
        log.exception("chat.multimodal_error", session_id=sid)
        raise HTTPException(status_code=500, detail="暂时无法处理，请稍后重试") from e

    final_response = result.get("final_response", "系统处理异常，请稍后重试")

    sources = _chat_sources(result)
    await short_term_memory.add_message(sid, "assistant", final_response, metadata=sources)
    await short_term_memory.upsert_session(sid, user_id=user_id, last_message=final_response[:120])

    return {
        "response": final_response,
        "session_id": sid,
        "intent": result.get("intent", "unknown"),
        **sources,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "api.main:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8000")),
        reload=True,
    )
