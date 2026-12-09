"""
Prometheus 指标 — 自定义业务指标 + FastAPI Instrumentator
"""

from __future__ import annotations

from prometheus_client import Counter, Histogram, Gauge

# ─── Agent 指标 ───

AGENT_LATENCY = Histogram(
    "agent_latency_seconds",
    "Agent 调用延迟（秒）",
    labelnames=["agent_name"],
    buckets=[0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0],
)

AGENT_CALLS = Counter(
    "agent_calls_total",
    "Agent 调用次数",
    labelnames=["agent_name", "status"],  # status: success / error
)

# ─── LLM 指标 ───

LLM_TOKENS = Counter(
    "llm_tokens_total",
    "LLM Token 消耗",
    labelnames=["model", "type"],  # type: prompt / completion / total
)

LLM_LATENCY = Histogram(
    "llm_latency_seconds",
    "LLM 调用延迟（秒）",
    labelnames=["model"],
    buckets=[0.5, 1.0, 2.0, 5.0, 10.0, 30.0],
)

# ─── 合规指标 ───

COMPLIANCE_CHECKS = Counter(
    "compliance_checks_total",
    "合规检查次数",
    labelnames=["result"],  # result: pass / block
)

COMPLIANCE_VIOLATIONS = Counter(
    "compliance_violations_total",
    "合规违规次数",
    labelnames=["violation_type"],
)

# ─── MCP 工具指标 ───

TOOL_CALLS = Counter(
    "mcp_tool_calls_total",
    "MCP 工具调用次数",
    labelnames=["tool_name", "status"],
)

TOOL_LATENCY = Histogram(
    "mcp_tool_latency_seconds",
    "MCP 工具调用延迟（秒）",
    labelnames=["tool_name"],
    buckets=[0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
)

# ─── 会话指标 ───

ACTIVE_SESSIONS = Gauge(
    "active_sessions",
    "当前活跃会话数",
)

TOTAL_MESSAGES = Counter(
    "messages_total",
    "消息总数",
    labelnames=["role"],  # role: user / assistant
)


def setup_prometheus_instrumentation(app) -> None:
    """挂载 Prometheus 指标到 FastAPI 应用"""
    try:
        from prometheus_fastapi_instrumentator import Instrumentator

        Instrumentator().instrument(app).expose(app, endpoint="/metrics/prometheus", include_in_schema=False)
    except ImportError:
        pass
