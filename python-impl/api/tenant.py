"""
多租户隔离 — tenant_id 贯穿所有层

实现：
1. API 层：从 Header/Query 提取 tenant_id
2. 记忆层：tenant_id 作为 key 前缀
3. 向量库：按 tenant 分区（不同 index 文件）
4. 数据库：tenant_id 字段 + 查询过滤
"""

from __future__ import annotations

import os
from contextvars import ContextVar
from typing import Any

from fastapi import Request, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware

# 当前请求的 tenant_id（ContextVar 保证线程/协程隔离）
current_tenant: ContextVar[str] = ContextVar("current_tenant", default="default")


def get_tenant_id() -> str:
    """获取当前租户 ID"""
    return current_tenant.get()


def set_tenant_id(tenant_id: str) -> None:
    """设置当前租户 ID"""
    current_tenant.set(tenant_id)


class TenantMiddleware(BaseHTTPMiddleware):
    """
    多租户中间件 — 从请求头 X-Tenant-Id 提取租户 ID。
    未指定则使用 "default"。
    """

    async def dispatch(self, request: Request, call_next):
        tenant_id = request.headers.get("x-tenant-id", "default")
        # 校验租户 ID 格式（字母数字下划线连字符）
        if not self._is_valid_tenant_id(tenant_id):
            raise HTTPException(status_code=400, detail="无效的租户 ID 格式")
        token = current_tenant.set(tenant_id)
        try:
            response = await call_next(request)
            response.headers["X-Tenant-Id"] = tenant_id
            return response
        finally:
            current_tenant.reset(token)

    @staticmethod
    def _is_valid_tenant_id(tenant_id: str) -> bool:
        """校验租户 ID"""
        import re
        return bool(re.match(r"^[a-zA-Z0-9_-]{1,64}$", tenant_id))


class TenantAwareStore:
    """
    租户感知存储包装器。
    为每个租户维护独立的命名空间。
    """

    def __init__(self, base_path: str = "./vector_store"):
        self._base_path = base_path
        self._stores: dict[str, Any] = {}

    def get_index_path(self, tenant_id: str, name: str = "faiss_index") -> str:
        """获取租户专属索引路径"""
        return os.path.join(self._base_path, f"tenant_{tenant_id}", name)

    def get_store(self, tenant_id: str, factory) -> Any:
        """获取租户专属存储实例（懒加载）"""
        if tenant_id not in self._stores:
            self._stores[tenant_id] = factory()
        return self._stores[tenant_id]


def tenant_key(tenant_id: str, key: str) -> str:
    """生成租户隔离的 key"""
    return f"tenant:{tenant_id}:{key}"
