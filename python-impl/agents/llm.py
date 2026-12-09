"""
LLM 工厂 — 延迟导入避免 torch + faiss C 扩展冲突。

每次创建时读取 RuntimeSettings，保证设置页热更新后新请求生效。
支持 FALLBACK_MODEL：主模型调用失败时自动切换备用模型重试一次。
"""

from __future__ import annotations

import os
from typing import Any

from config.logging_config import get_logger

log = get_logger(__name__)


def get_chat_openai_class():
    """延迟获取 ChatOpenAI 类"""
    from langchain_openai import ChatOpenAI
    return ChatOpenAI


def _apply_runtime_defaults(kwargs: dict[str, Any]) -> dict[str, Any]:
    from config.settings import RuntimeSettings

    out = dict(kwargs)
    if "model" not in out:
        out["model"] = RuntimeSettings.get("MODEL_NAME") or "gpt-4o"
    if "temperature" not in out:
        try:
            out["temperature"] = float(RuntimeSettings.get("MODEL_TEMPERATURE") or "0.7")
        except ValueError:
            out["temperature"] = 0.7
    if "max_tokens" not in out:
        try:
            out["max_tokens"] = int(RuntimeSettings.get("MODEL_MAX_TOKENS") or "2048")
        except ValueError:
            out["max_tokens"] = 2048
    # langchain-openai: timeout / request_timeout
    if "timeout" not in out and "request_timeout" not in out:
        try:
            out["timeout"] = float(RuntimeSettings.get("MODEL_TIMEOUT") or "30")
        except ValueError:
            out["timeout"] = 30.0

    if "openai_api_base" not in out:
        env_base_url = RuntimeSettings.get("OPENAI_BASE_URL") or os.getenv("OPENAI_BASE_URL")
        if env_base_url:
            out["openai_api_base"] = env_base_url.rstrip("/")

    if "openai_api_key" not in out:
        env_api_key = RuntimeSettings.get("OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY")
        if env_api_key:
            out["openai_api_key"] = env_api_key
    return out


def create_llm(**kwargs: Any) -> Any:
    """创建 ChatOpenAI 实例（延迟导入），默认参数来自 RuntimeSettings。"""
    cls = get_chat_openai_class()
    return cls(**_apply_runtime_defaults(kwargs))


def create_traced_runtime_llm(**overrides: Any) -> Any:
    """带 Token 追踪的运行时 LLM（参数来自当前设置）。"""
    from tracing.otel_config import create_traced_chat_openai
    return create_traced_chat_openai(**_apply_runtime_defaults(overrides))


class RuntimeLLMProxy:
    """
    LLM 代理：每次调用按当前 RuntimeSettings 构建底层客户端。
    主模型失败时用 FALLBACK_MODEL 重试一次。
    """

    def __init__(self, **overrides: Any):
        self._overrides = overrides

    def _build(self, model: str | None = None) -> Any:
        kw = dict(self._overrides)
        if model:
            kw["model"] = model
        return create_traced_runtime_llm(**kw)

    async def ainvoke(self, *args: Any, **kwargs: Any) -> Any:
        from config.settings import RuntimeSettings
        primary = self._build()
        try:
            return await primary.ainvoke(*args, **kwargs)
        except Exception as e:
            fallback = (RuntimeSettings.get("FALLBACK_MODEL") or "").strip()
            current = getattr(primary, "model_name", None) or getattr(primary, "model", None)
            if not fallback or fallback == current:
                raise
            log.warning("llm.fallback_retry", error=str(e), fallback=fallback)
            return await self._build(model=fallback).ainvoke(*args, **kwargs)

    def invoke(self, *args: Any, **kwargs: Any) -> Any:
        from config.settings import RuntimeSettings
        primary = self._build()
        try:
            return primary.invoke(*args, **kwargs)
        except Exception as e:
            fallback = (RuntimeSettings.get("FALLBACK_MODEL") or "").strip()
            current = getattr(primary, "model_name", None) or getattr(primary, "model", None)
            if not fallback or fallback == current:
                raise
            log.warning("llm.fallback_retry", error=str(e), fallback=fallback)
            return self._build(model=fallback).invoke(*args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        # 透传 bind / with_config 等；注意每次新建客户端
        return getattr(self._build(), name)


def get_runtime_llm(**overrides: Any) -> RuntimeLLMProxy:
    """供 Graph / Agent 使用的热更新 LLM。"""
    return RuntimeLLMProxy(**overrides)
