"""
结构化 JSON 日志配置 — structlog + stdlib logging 统一输出。

输出格式：每行一个 JSON 对象，包含 timestamp / level / event / logger 必备字段，
以及通过 contextvars 绑定的 request_id / session_id / user_id 等请求级字段。
"""
from __future__ import annotations

import logging
import sys

import structlog

from config.settings import RuntimeSettings

_configured = False


def configure_logging() -> None:
    """
    初始化全局结构化日志。

    在 FastAPI lifespan() 中调用一次。幂等：重复调用不重复配置。
    """
    global _configured
    if _configured:
        return

    log_level = RuntimeSettings.get("LOG_LEVEL") or "INFO"
    # LOG_FORMAT 保留扩展位，当前仅实现 "json"
    _ = RuntimeSettings.get("LOG_FORMAT") or "json"

    # ── stdlib logging 底层 handler（输出到 stdout，容器友好）──
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))

    root_logger = logging.getLogger()
    # 避免重复添加 handler
    if not root_logger.handlers:
        root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))

    # ── structlog 处理器链 ──
    shared_processors = [
        structlog.contextvars.merge_contextvars,  # 注入 request_id / session_id 等
        structlog.processors.add_log_level,  # level 字段
        structlog.processors.StackInfoRenderer(),  # 异常栈
        structlog.dev.set_exc_info,  # 异常详情
        structlog.processors.TimeStamper(fmt="iso"),  # ISO8601 timestamp
        structlog.processors.CallsiteParameterAdder(  # 源码位置（func_name）
            [structlog.processors.CallsiteParameter.FUNC_NAME],
        ),
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,  # 交给 stdlib formatter
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, log_level.upper(), logging.INFO)
        ),
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),  # 走 stdlib logging
        cache_logger_on_first_use=True,
    )

    # ── stdlib handler 使用 ProcessorFormatter 输出 JSON ──
    for h in root_logger.handlers:
        h.setFormatter(
            structlog.stdlib.ProcessorFormatter(
                processor=structlog.processors.JSONRenderer(),
                foreign_pre_chain=shared_processors,
            )
        )

    _configured = True


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """
    获取模块级结构化日志器。

    用法：
        from config.logging_config import get_logger
        log = get_logger(__name__)
        log.info("agent.route", agent="supervisor", intent="knowledge_rag")
    """
    return structlog.get_logger(name)
