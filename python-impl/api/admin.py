"""
管理配置 API — 运行时配置热更新

端点：
- GET    /api/admin/settings         获取所有配置（按分组）
- PUT    /api/admin.settings         批量更新配置
- POST   /api/admin/settings/validate 校验配置值
- GET    /api/admin/settings/readonly 获取只读配置（展示用）

所有端点需要 admin 角色。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.dependencies import require_admin
from api.response import ok
from config.settings import RuntimeSettings

router = APIRouter(prefix="/api/admin/settings", tags=["admin-settings"])


# ── 请求/响应模型 ──

class SettingItem(BaseModel):
    value: str
    readonly: bool = False
    secret: bool = False
    configured: bool = False
    hint: str | None = None


class SettingsGroup(BaseModel):
    model: dict[str, SettingItem]
    compliance: dict[str, SettingItem]
    notification: dict[str, SettingItem]
    storage: dict[str, SettingItem]


class SettingsUpdateRequest(BaseModel):
    updates: dict[str, str] = Field(..., description="需要更新的配置项")


class ValidateRequest(BaseModel):
    key: str
    value: str


class ValidateResponse(BaseModel):
    valid: bool
    error: str | None = None


class ReadonlySettingsResponse(BaseModel):
    DATABASE_URL: str
    OTEL_EXPORTER_OTLP_ENDPOINT: str
    JWT_SECRET_KEY: str


# ── API 端点 ──

@router.get("", dependencies=[Depends(require_admin)])
async def get_settings() -> dict[str, Any]:
    """获取所有可配置项（按分组）+ 可用模型列表"""
    return ok({
        "settings": RuntimeSettings.get_all(),
        "available_models": RuntimeSettings.AVAILABLE_MODELS,
    })


@router.put("", dependencies=[Depends(require_admin)])
async def update_settings(request: SettingsUpdateRequest) -> dict[str, Any]:
    """
    批量更新配置。

    更新后立即生效（内存 + 持久化到 .env），无需重启服务。
    """
    updates = dict(request.updates)
    # 密钥留空 = 保持现有 Key，不做覆盖
    if not str(updates.get("OPENAI_API_KEY", "")).strip():
        updates.pop("OPENAI_API_KEY", None)

    for key, value in updates.items():
        error = RuntimeSettings.validate(key, value)
        if error:
            raise HTTPException(status_code=400, detail=f"{key}: {error}")

    try:
        applied = RuntimeSettings.update(updates)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # 部分项写入 .env 后需重启进程才完全接管（向量库类型、链路追踪端点）
    restart_keys = {"VECTOR_DB", "OTEL_EXPORTER_OTLP_ENDPOINT"} & set(applied.keys())
    msg = f"已更新 {len(applied)} 项配置"
    if restart_keys:
        msg += f"；其中 {', '.join(sorted(restart_keys))} 建议重启服务后完全生效"

    return ok({
        "message": msg,
        "applied": applied,
        "restart_recommended": sorted(restart_keys),
    })


@router.post("/validate", dependencies=[Depends(require_admin)])
async def validate_setting(request: ValidateRequest) -> dict[str, Any]:
    """校验单个配置值"""
    error = RuntimeSettings.validate(request.key, request.value)
    return ok({"valid": error is None, "error": error})


class TestLLMRequest(BaseModel):
    model: str | None = None
    base_url: str | None = None
    api_key: str | None = None


@router.post("/test-llm", dependencies=[Depends(require_admin)])
async def test_llm_connection(request: TestLLMRequest) -> dict[str, Any]:
    """用当前或临时填写的模型 / Base URL / Key 发起一次最小调用，验证连通性。"""
    import time

    from langchain_core.messages import HumanMessage

    from agents.llm import create_llm

    kwargs: dict[str, Any] = {"temperature": 0, "max_tokens": 16, "timeout": 20}
    if request.model:
        kwargs["model"] = request.model
    if request.base_url:
        kwargs["openai_api_base"] = request.base_url.rstrip("/")
    if request.api_key:
        # 容忍带引号的粘贴值
        kwargs["openai_api_key"] = request.api_key.strip().strip("'\"")

    started = time.time()
    try:
        llm = create_llm(**kwargs)
        reply = await llm.ainvoke([HumanMessage(content="只回复两个字：ok")])
        return ok({
            "ok": True,
            "model": kwargs.get("model") or RuntimeSettings.get("MODEL_NAME"),
            "base_url": kwargs.get("openai_api_base") or RuntimeSettings.get("OPENAI_BASE_URL"),
            "latency_ms": round((time.time() - started) * 1000, 1),
            "reply": (reply.content or "")[:120],
        })
    except Exception as exc:  # noqa: BLE001 - 需要把错误原因回给管理员
        message = str(exc)[:300]
        key = kwargs.get("openai_api_key") or RuntimeSettings.get("OPENAI_API_KEY")
        if key:
            message = message.replace(key, "***")
        raise HTTPException(status_code=400, detail=f"连接失败: {type(exc).__name__}: {message}")


@router.get("/readonly", dependencies=[Depends(require_admin)])
async def get_readonly_settings() -> dict[str, Any]:
    """获取只读配置（脱敏展示）"""
    mask = RuntimeSettings.mask

    return ok({
        "DATABASE_URL": RuntimeSettings.get("DATABASE_URL"),
        "OTEL_EXPORTER_OTLP_ENDPOINT": RuntimeSettings.get("OTEL_EXPORTER_OTLP_ENDPOINT"),
        "JWT_SECRET_KEY": mask(RuntimeSettings.get("JWT_SECRET_KEY")),
    })
