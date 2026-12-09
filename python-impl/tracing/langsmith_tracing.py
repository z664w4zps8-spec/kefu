"""
LangSmith 集成 — LLM 调用追踪 + Prompt 版本管理

环境变量：
- LANGSMITH_API_KEY
- LANGSMITH_PROJECT
- LANGSMITH_TRACING=true/false（默认 false）
"""

from __future__ import annotations

import os
from typing import Any


def is_langsmith_enabled() -> bool:
    """检查是否启用 LangSmith"""
    return (
        os.getenv("LANGSMITH_TRACING", "").lower() in ("true", "1", "yes")
        and bool(os.getenv("LANGSMITH_API_KEY"))
    )


def get_langsmith_callbacks() -> list[Any]:
    """获取 LangSmith 回调列表（供 LangGraph 使用）"""
    if not is_langsmith_enabled():
        return []

    try:
        from langsmith import Client
        from langchain.callbacks import LangChainTracer

        client = Client(api_key=os.getenv("LANGSMITH_API_KEY"))
        tracer = LangChainTracer(
            project_name=os.getenv("LANGSMITH_PROJECT", "smart-cs-agent"),
            client=client,
        )
        return [tracer]
    except ImportError:
        return []


def init_langsmith() -> None:
    """初始化 LangSmith 环境变量"""
    if not is_langsmith_enabled():
        return

    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_API_KEY"] = os.getenv("LANGSMITH_API_KEY", "")
    project = os.getenv("LANGSMITH_PROJECT", "smart-cs-agent")
    if project:
        os.environ["LANGCHAIN_PROJECT"] = project


def get_run_config(extra: dict | None = None) -> dict:
    """获取 LangGraph run config（含 LangSmith 回调）"""
    config = {"callbacks": get_langsmith_callbacks()}
    if extra:
        config.update(extra)
    return config


class PromptRegistry:
    """
    Prompt 版本管理（简化版）。

    生产环境建议：
    - Prompt 模板存储在 DB + Git 版本
    - 支持灰度（按 user_id hash 分流）
    """

    def __init__(self):
        self._prompts: dict[str, dict[str, str]] = {}

    def register(self, name: str, version: str, template: str) -> None:
        """注册 Prompt 版本"""
        if name not in self._prompts:
            self._prompts[name] = {}
        self._prompts[name][version] = template

    def get(self, name: str, version: str = "latest") -> str | None:
        """获取 Prompt 模板"""
        versions = self._prompts.get(name, {})
        if not versions:
            return None
        if version == "latest":
            # 返回最后注册的版本
            return next(reversed(list(versions.values())))
        return versions.get(version)

    def list_versions(self, name: str) -> list[str]:
        """列出所有版本"""
        return list(self._prompts.get(name, {}).keys())


# 全局单例
prompt_registry = PromptRegistry()
