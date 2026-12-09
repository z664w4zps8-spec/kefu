"""
全链路追踪 — OpenTelemetry集成
为每个Agent调用创建Span，记录延迟、Token消耗、路由决策等关键指标。
支持导出到Jaeger/Zipkin/LangSmith等后端。

导出策略（避免把 Span JSON 刷满业务终端）：
- OTEL_EXPORTER_OTLP_ENDPOINT 有值 → OTLP（Jaeger 等）
- OTEL_CONSOLE_EXPORT=true → ConsoleSpanExporter（调试用）
- 否则只建 TracerProvider，不挂导出器（Span 仍可用于进程内装饰器）
"""

from __future__ import annotations

import functools
import os
import time
from typing import Any, Callable

try:
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
    from opentelemetry.sdk.resources import Resource

    _HAS_OTEL = True
except ImportError:
    _HAS_OTEL = False


_tracer = None
_metrics = None


def init_tracer(
    service_name: str = "smart-cs-multi-agent",
    otlp_endpoint: str | None = None,
) -> None:
    """
    初始化OpenTelemetry追踪器。

    Args:
        service_name: 服务名称
        otlp_endpoint: OTLP 收集器地址；空则不自动打 Console（需 OTEL_CONSOLE_EXPORT=true）
    """
    global _tracer

    if not _HAS_OTEL:
        return

    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)

    endpoint = (otlp_endpoint or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") or "").strip()
    console_export = os.getenv("OTEL_CONSOLE_EXPORT", "").lower() in {"1", "true", "yes"}

    exporter = None
    if endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
            # 兼容 http://host:4317 与 host:4317
            exporter = OTLPSpanExporter(endpoint=endpoint, insecure=True)
        except ImportError:
            # 未安装 OTLP 包时，仅在显式开启 console 时降级
            if console_export:
                exporter = ConsoleSpanExporter()
    elif console_export:
        exporter = ConsoleSpanExporter()

    if exporter is not None:
        provider.add_span_processor(BatchSpanProcessor(exporter))

    trace.set_tracer_provider(provider)
    _tracer = trace.get_tracer(service_name)


def get_tracer():
    """获取全局Tracer实例"""
    global _tracer
    if _tracer is None:
        if _HAS_OTEL:
            _tracer = trace.get_tracer("smart-cs-multi-agent")
        else:
            return None
    return _tracer


def trace_agent_call(agent_name: str) -> Callable:
    """
    Agent调用追踪装饰器。

    为每个Agent方法创建一个Span，记录：
    - agent.name: Agent名称
    - agent.duration_ms: 调用耗时
    - agent.input_size: 输入大小
    - agent.success: 是否成功

    用法：
        @trace_agent_call("knowledge_rag")
        async def process(self, state):
            ...
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs) -> Any:
            tracer = get_tracer()

            if tracer is None:
                return await func(*args, **kwargs)

            span_name = f"agent.{agent_name}.{func.__name__}"

            with tracer.start_as_current_span(span_name) as span:
                span.set_attribute("agent.name", agent_name)
                span.set_attribute("agent.method", func.__name__)

                start_time = time.time()
                try:
                    result = await func(*args, **kwargs)
                    duration_ms = (time.time() - start_time) * 1000

                    span.set_attribute("agent.duration_ms", duration_ms)
                    span.set_attribute("agent.success", True)
                    if _metrics is not None:
                        _metrics.record_call(agent_name, duration_ms, True)
                    # Prometheus 指标
                    try:
                        from api.metrics import AGENT_LATENCY, AGENT_CALLS
                        AGENT_LATENCY.labels(agent_name=agent_name).observe(duration_ms / 1000.0)
                        AGENT_CALLS.labels(agent_name=agent_name, status="success").inc()
                    except Exception:
                        pass

                    if isinstance(result, dict):
                        span.set_attribute("agent.result_keys", str(list(result.keys())))

                    return result

                except Exception as e:
                    duration_ms = (time.time() - start_time) * 1000
                    span.set_attribute("agent.duration_ms", duration_ms)
                    span.set_attribute("agent.success", False)
                    span.set_attribute("agent.error", str(e))
                    if _metrics is not None:
                        _metrics.record_call(agent_name, duration_ms, False)
                    try:
                        from api.metrics import AGENT_LATENCY, AGENT_CALLS
                        AGENT_LATENCY.labels(agent_name=agent_name).observe(duration_ms / 1000.0)
                        AGENT_CALLS.labels(agent_name=agent_name, status="error").inc()
                    except Exception:
                        pass
                    span.record_exception(e)
                    raise

        return wrapper
    return decorator


# 业务 Agent → 用于看板的主指标键（优先用 process 级，避免子步骤灌爆图表）
_BUSINESS_AGENT_PRIMARY = {
    "supervisor": "supervisor",
    "intent_router": "intent_router_process",
    "knowledge_rag": "knowledge_rag_process",
    "ticket_handler": "ticket_handler_process",
    "compliance_checker": "compliance_process",
}

# 主键缺失时的回退键
_BUSINESS_AGENT_FALLBACK = {
    "supervisor": ["supervisor_synthesize", "supervisor"],
    "intent_router": ["intent_router", "intent_router_process"],
    "knowledge_rag": ["knowledge_rag", "rag_generate"],
    "ticket_handler": ["ticket_handler", "ticket_analyze"],
    "compliance_checker": ["compliance_full_check", "compliance_rule_check"],
}


class AgentMetrics:
    """Agent / 请求级指标收集器（进程内存，供 Dashboard）"""

    def __init__(self):
        self._call_counts: dict[str, int] = {}
        self._total_duration: dict[str, float] = {}
        self._error_counts: dict[str, int] = {}
        # 对话请求级（/api/chat、/api/chat/stream）
        self._request_count: int = 0
        self._request_success: int = 0
        self._request_error: int = 0
        self._request_total_ms: float = 0.0

    def record_call(self, agent_name: str, duration_ms: float, success: bool):
        self._call_counts[agent_name] = self._call_counts.get(agent_name, 0) + 1
        self._total_duration[agent_name] = self._total_duration.get(agent_name, 0.0) + duration_ms
        if not success:
            self._error_counts[agent_name] = self._error_counts.get(agent_name, 0) + 1

    def record_request(self, duration_ms: float, success: bool) -> None:
        """记录一次端到端对话请求"""
        self._request_count += 1
        self._request_total_ms += max(0.0, duration_ms)
        if success:
            self._request_success += 1
        else:
            self._request_error += 1

    def _entry(self, key: str) -> dict[str, Any] | None:
        calls = self._call_counts.get(key, 0)
        if calls <= 0:
            return None
        total_ms = self._total_duration.get(key, 0.0)
        errors = self._error_counts.get(key, 0)
        return {
            "total_calls": calls,
            "avg_duration_ms": round(total_ms / calls, 2) if calls else 0,
            "error_rate": round(errors / calls, 4) if calls else 0,
        }

    def get_summary(self) -> dict[str, Any]:
        """原始装饰器级汇总（调试用）"""
        summary = {}
        for agent_name in self._call_counts:
            entry = self._entry(agent_name)
            if entry:
                summary[agent_name] = entry
        return summary

    def get_business_agent_summary(self) -> dict[str, Any]:
        """仅业务 Agent，供 Dashboard 图表"""
        out: dict[str, Any] = {}
        for label, primary in _BUSINESS_AGENT_PRIMARY.items():
            entry = self._entry(primary)
            if entry is None:
                for fb in _BUSINESS_AGENT_FALLBACK.get(label, []):
                    entry = self._entry(fb)
                    if entry is not None:
                        break
            if entry is not None:
                out[label] = entry
        return out

    def get_overview(
        self,
        *,
        registered_tools: int = 0,
        tool_call_log: list[dict] | None = None,
    ) -> dict[str, Any]:
        """Dashboard 顶部卡片口径"""
        req = self._request_count
        avg_ms = (self._request_total_ms / req) if req else 0.0
        success_rate = (self._request_success / req) if req else 0.0
        logs = tool_call_log or []
        active_tools = len({x.get("tool_name") for x in logs if x.get("tool_name")})
        return {
            "total_requests": req,
            "avg_latency_ms": round(avg_ms, 2),
            "success_rate": round(success_rate, 4),
            "registered_tools": registered_tools,
            "active_tools": active_tools,
            "request_success": self._request_success,
            "request_error": self._request_error,
        }

    def get_dashboard(
        self,
        *,
        registered_tools: int = 0,
        tool_call_log: list[dict] | None = None,
    ) -> dict[str, Any]:
        logs = tool_call_log or []
        return {
            "overview": self.get_overview(
                registered_tools=registered_tools,
                tool_call_log=logs,
            ),
            "agent_metrics": self.get_business_agent_summary(),
            "tool_call_log": logs,
        }

def set_agent_metrics(metrics: AgentMetrics) -> None:
    """注册全局 Agent 指标收集器，供 trace 装饰器写入 /api/metrics。"""
    global _metrics
    _metrics = metrics


def annotate_llm_token_usage(response: Any) -> None:
    """将 LangChain AIMessage 的 token_usage 写入当前 Span。"""
    if not _HAS_OTEL:
        return
    span = trace.get_current_span()
    if not span.is_recording():
        return
    meta = getattr(response, "response_metadata", None) or {}
    usage = meta.get("token_usage") or meta.get("usage") or {}
    if not usage:
        return
    prompt = usage.get("prompt_tokens") or usage.get("input_tokens")
    completion = usage.get("completion_tokens") or usage.get("output_tokens")
    total = usage.get("total_tokens")
    if prompt is not None:
        span.set_attribute("llm.prompt_tokens", int(prompt))
    if completion is not None:
        span.set_attribute("llm.completion_tokens", int(completion))
    if total is not None:
        span.set_attribute("llm.total_tokens", int(total))


def create_traced_chat_openai(**kwargs: Any) -> Any:
    """
    创建带 Token 追踪的 ChatOpenAI 实例。

    自动从环境变量读取 OPENAI_API_KEY 和 OPENAI_BASE_URL，
    未传入时 fallback 到默认值。
    """
    import os
    from langchain_openai import ChatOpenAI

    # 自动注入 base_url（如果调用方未显式传入）
    # langchain-openai 参数名: openai_api_base
    if "openai_api_base" not in kwargs:
        env_base_url = os.getenv("OPENAI_BASE_URL")
        if env_base_url:
            kwargs["openai_api_base"] = env_base_url.rstrip("/")

    # 自动注入 api_key（如果调用方未显式传入）
    if "openai_api_key" not in kwargs:
        env_api_key = os.getenv("OPENAI_API_KEY")
        if env_api_key:
            kwargs["openai_api_key"] = env_api_key

    class TracedChatOpenAI(ChatOpenAI):
        async def ainvoke(self, input, config=None, **kw):
            resp = await super().ainvoke(input, config=config, **kw)
            annotate_llm_token_usage(resp)
            return resp

    return TracedChatOpenAI(**kwargs)
