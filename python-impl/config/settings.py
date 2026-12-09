"""
运行时配置管理 — 支持热更新

从 .env 加载初始值，运行时可通过 API 修改。
修改后立即生效（无需重启服务），同时持久化到 .env 文件。
"""

from __future__ import annotations

import os
import threading
from typing import Any

from dotenv import set_key, dotenv_values

_ENV_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")

_lock = threading.Lock()
_update_hooks: list = []


def _load_env() -> dict[str, str]:
    """读取当前 .env 文件内容"""
    if os.path.exists(_ENV_PATH):
        return {k: v for k, v in dotenv_values(_ENV_PATH).items() if v is not None}
    return {}


def register_settings_hook(hook) -> None:
    """配置更新后回调：hook(applied: dict[str, str])"""
    _update_hooks.append(hook)


class RuntimeSettings:
    """
    运行时配置单例。

    读取优先级：os.environ > .env 文件 > 默认值
    写入时同步更新 os.environ + .env 文件（持久化）
    """

    # ── 可热更新的配置项及默认值 ──
    DEFAULTS: dict[str, str] = {
        "OPENAI_BASE_URL": "https://api.openai.com/v1",
        "OPENAI_API_KEY": "",
        "MODEL_NAME": "gpt-4o",
        "MODEL_TEMPERATURE": "0.7",
        "MODEL_MAX_TOKENS": "2048",
        "MODEL_TIMEOUT": "30",
        "FALLBACK_MODEL": "gpt-4o-mini",
        "SYSTEM_PROMPT": "你是一个专业的智能客服助手，请准确、礼貌地回答用户问题。",
        "ENABLE_PII": "true",
        "ENABLE_SENSITIVE_WORD": "true",
        "ENABLE_RATE_LIMIT": "true",
        "MAX_MESSAGES_PER_SESSION": "20",
        "ENABLE_EMAIL": "true",
        "ENABLE_WEBHOOK": "false",
        "WEBHOOK_URL": "",
        "ALERT_THRESHOLD": "5",
        "REDIS_URL": "redis://localhost:6379/0",
        "VECTOR_DB": "faiss",
        "FAISS_INDEX_PATH": "./vector_store/faiss_index",
        "SESSION_TTL": "86400",
        "OTEL_EXPORTER_OTLP_ENDPOINT": "",
        "LOG_LEVEL": "INFO",
        "LOG_FORMAT": "json",
    }

    # ── 可用模型列表（前端下拉选项） ──
    AVAILABLE_MODELS: list[dict[str, str]] = [
        {"value": "gpt-4o", "label": "GPT-4o (OpenAI)"},
        {"value": "gpt-4o-mini", "label": "GPT-4o Mini (OpenAI)"},
        {"value": "claude-3.5-sonnet", "label": "Claude 3.5 Sonnet (Anthropic)"},
        {"value": "deepseek-chat", "label": "DeepSeek Chat (DeepSeek)"},
        {"value": "qwen-plus", "label": "Qwen Plus (DashScope 通义千问)"},
        {"value": "qwen-turbo", "label": "Qwen Turbo (DashScope 通义千问)"},
        {"value": "qwen-max", "label": "Qwen Max (DashScope 通义千问)"},
    ]

    # ── 只读配置（展示用，不可通过 API 修改） ──
    READONLY_KEYS = {"JWT_SECRET_KEY", "DATABASE_URL"}

    # ── 敏感配置：读取时脱敏；写入时留空表示保持原值 ──
    SECRET_KEYS = {"OPENAI_API_KEY"}

    @classmethod
    def get(cls, key: str) -> str:
        """获取单个配置值。优先级：os.environ > .env > DEFAULTS"""
        if key in os.environ and os.environ[key] != "":
            return os.environ[key]
        env = _load_env()
        if key in env and env[key] != "":
            return env[key]
        return cls.DEFAULTS.get(key, "")

    @classmethod
    def snapshot(cls, *keys: str) -> dict[str, str]:
        """读取同一批设置，避免一次问答混用修改前后的模型配置。"""
        with _lock:
            stored = _load_env()
            return {
                key: os.getenv(key) or stored.get(key) or cls.DEFAULTS.get(key, "")
                for key in keys
            }

    @classmethod
    def is_truthy(cls, key: str) -> bool:
        return cls.get(key).lower() in ("true", "1", "yes")

    @staticmethod
    def mask(value: str) -> str:
        """敏感值脱敏展示：sk-a****wxyz"""
        if not value:
            return ""
        if len(value) <= 8:
            return "****"
        return f"{value[:4]}****{value[-4:]}"

    @classmethod
    def get_all(cls) -> dict[str, dict[str, Any]]:
        """
        获取所有配置，按分组返回。

        Returns:
            {
                "model": {"MODEL_NAME": {"value": "...", "readonly": false}, ...},
                "compliance": {...},
                "notification": {...},
                "storage": {...},
            }
        """
        groups: dict[str, list[str]] = {
            "model": [
                "OPENAI_BASE_URL", "MODEL_NAME", "MODEL_TEMPERATURE", "MODEL_MAX_TOKENS",
                "MODEL_TIMEOUT", "FALLBACK_MODEL", "SYSTEM_PROMPT", "OPENAI_API_KEY",
            ],
            "compliance": [
                "ENABLE_PII", "ENABLE_SENSITIVE_WORD", "ENABLE_RATE_LIMIT",
                "MAX_MESSAGES_PER_SESSION",
            ],
            "notification": [
                "ENABLE_EMAIL", "ENABLE_WEBHOOK", "WEBHOOK_URL", "ALERT_THRESHOLD",
            ],
            "storage": [
                "REDIS_URL", "VECTOR_DB", "FAISS_INDEX_PATH", "SESSION_TTL",
                "OTEL_EXPORTER_OTLP_ENDPOINT",
            ],
            "logging": [
                "LOG_LEVEL", "LOG_FORMAT",
            ],
        }

        result: dict[str, dict[str, Any]] = {}
        for group, keys in groups.items():
            result[group] = {}
            for key in keys:
                raw = cls.get(key)
                secret = key in cls.SECRET_KEYS
                item: dict[str, Any] = {
                    "value": "" if secret else raw,
                    "readonly": key in cls.READONLY_KEYS,
                }
                if secret:
                    item.update({
                        "secret": True,
                        "configured": bool(raw),
                        "hint": cls.mask(raw) if raw else "",
                    })
                result[group][key] = item
        return result

    @classmethod
    def update(cls, updates: dict[str, str]) -> dict[str, str]:
        """
        批量更新配置。

        Args:
            updates: {key: new_value} — 仅包含需要修改的项

        Returns:
            实际更新的键值对

        Raises:
            ValueError: 如果尝试修改只读配置
        """
        with _lock:
            env = _load_env()
            applied: dict[str, str] = {}

            for key, value in updates.items():
                if key in cls.READONLY_KEYS:
                    raise ValueError(f"配置项 {key} 是只读的，不可修改")
                if key not in cls.DEFAULTS:
                    raise ValueError(f"未知配置项: {key}")

                str_value = str(value).strip()
                if key in cls.SECRET_KEYS:
                    # 容忍用户粘贴带引号的 Key（含 .env 的引号写法）
                    str_value = str_value.strip("'\"")
                    # 密钥留空表示保持原值（前端不回显明文）
                    if not str_value:
                        continue
                os.environ[key] = str_value
                env[key] = str_value
                applied[key] = str_value

            # 持久化到 .env（不存在则创建）
            if applied:
                if not os.path.exists(_ENV_PATH):
                    with open(_ENV_PATH, "a", encoding="utf-8"):
                        pass
                for key, value in applied.items():
                    set_key(_ENV_PATH, key, value)

            for hook in list(_update_hooks):
                try:
                    hook(applied)
                except Exception:
                    pass

            return applied

    @classmethod
    def validate(cls, key: str, value: str) -> str | None:
        """校验配置值，返回错误信息或 None（合法）"""
        if key == "OPENAI_BASE_URL" and value:
            if not (value.startswith("http://") or value.startswith("https://")):
                return "Base URL 必须以 http:// 或 https:// 开头"
        if key == "OPENAI_API_KEY" and value and len(value) < 8:
            return "API Key 长度过短"
        if key == "MODEL_TEMPERATURE":
            try:
                v = float(value)
                if not (0.0 <= v <= 2.0):
                    return "temperature 必须在 0.0-2.0 之间"
            except ValueError:
                return "temperature 必须是数字"
        elif key in ("MODEL_MAX_TOKENS", "MODEL_TIMEOUT", "MAX_MESSAGES_PER_SESSION", "SESSION_TTL"):
            try:
                v = int(value)
                if v <= 0:
                    return "必须为正整数"
            except ValueError:
                return "必须为整数"
        elif key == "ALERT_THRESHOLD":
            try:
                v = int(value)
                if not (1 <= v <= 100):
                    return "告警阈值必须在 1-100 之间"
            except ValueError:
                return "必须为整数"
        elif key in ("ENABLE_PII", "ENABLE_SENSITIVE_WORD", "ENABLE_RATE_LIMIT", "ENABLE_EMAIL", "ENABLE_WEBHOOK"):
            if value.lower() not in ("true", "false", "1", "0", "yes", "no"):
                return "必须为布尔值 (true/false)"
        elif key == "VECTOR_DB":
            if value not in ("faiss", "milvus", "qdrant"):
                return "不支持的向量数据库"
        elif key == "LOG_LEVEL":
            if value.upper() not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
                return "非法日志级别"
        elif key == "LOG_FORMAT":
            if value not in ("json",):
                return "不支持的日志格式"
        return None
