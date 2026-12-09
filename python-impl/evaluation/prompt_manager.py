"""
Prompt 版本管理 — DB 存储 + Git 版本 + 灰度分流

功能：
1. Prompt 模板 CRUD
2. 版本历史管理
3. A/B 灰度分流（按 user_id hash）
4. 回滚能力
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from jinja2 import Template


@dataclass
class PromptVersion:
    """Prompt 版本"""
    id: int | None = None
    name: str = ""
    version: str = "v1"
    template: str = ""
    description: str = ""
    created_by: str = ""
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    is_active: bool = False
    traffic_percent: int = 0  # 灰度流量百分比 (0-100)


class PromptManager:
    """Prompt 版本管理器"""

    def __init__(self):
        self._prompts: dict[str, list[PromptVersion]] = {}  # name -> versions
        self._active: dict[str, PromptVersion] = {}  # name -> active version

    def register(
        self,
        name: str,
        template: str,
        version: str = "v1",
        description: str = "",
        created_by: str = "system",
        traffic_percent: int = 100,
    ) -> PromptVersion:
        """注册 Prompt 版本"""
        pv = PromptVersion(
            name=name,
            version=version,
            template=template,
            description=description,
            created_by=created_by,
            is_active=True,
            traffic_percent=traffic_percent,
        )

        if name not in self._prompts:
            self._prompts[name] = []
        self._prompts[name].append(pv)

        # 第一个版本或 100% 流量自动激活
        if traffic_percent == 100 or name not in self._active:
            self._active[name] = pv

        return pv

    def get(self, name: str, version: str | None = None, user_id: str | None = None) -> str | None:
        """
        获取 Prompt 模板。
        - 指定 version：返回该版本
        - 指定 user_id：按灰度分流
        - 默认：返回激活版本
        """
        if version:
            for pv in self._prompts.get(name, []):
                if pv.version == version:
                    return pv.template
            return None

        if user_id and name in self._active:
            # 灰度分流：按 user_id hash 决定版本
            versions = self._prompts.get(name, [])
            active_versions = [v for v in versions if v.is_active and v.traffic_percent > 0]
            if len(active_versions) > 1:
                bucket = int(hashlib.md5(f"{name}:{user_id}".encode()).hexdigest(), 16) % 100
                cumulative = 0
                for v in active_versions:
                    cumulative += v.traffic_percent
                    if bucket < cumulative:
                        return v.template

        if name in self._active:
            return self._active[name].template
        return None

    def render(self, name: str, variables: dict[str, Any], version: str | None = None, user_id: str | None = None) -> str | None:
        """渲染 Prompt 模板（Jinja2）"""
        template_str = self.get(name, version=version, user_id=user_id)
        if template_str is None:
            return None
        return Template(template_str).render(**variables)

    def activate(self, name: str, version: str) -> bool:
        """激活指定版本"""
        for pv in self._prompts.get(name, []):
            if pv.version == version:
                pv.is_active = True
                self._active[name] = pv
                return True
        return False

    def deactivate(self, name: str, version: str) -> bool:
        """停用指定版本"""
        for pv in self._prompts.get(name, []):
            if pv.version == version:
                pv.is_active = False
                if self._active.get(name) == pv:
                    del self._active[name]
                return True
        return False

    def rollback(self, name: str) -> PromptVersion | None:
        """回滚到上一个版本"""
        versions = self._prompts.get(name, [])
        if len(versions) < 2:
            return None
        # 停用当前版本
        current = self._active.get(name)
        if current:
            current.is_active = False
        # 激活上一个版本
        prev = versions[-2]
        prev.is_active = True
        self._active[name] = prev
        return prev

    def list_versions(self, name: str) -> list[PromptVersion]:
        """列出所有版本"""
        return self._prompts.get(name, [])

    def set_traffic(self, name: str, version: str, percent: int) -> bool:
        """设置灰度流量比例"""
        for pv in self._prompts.get(name, []):
            if pv.version == version:
                pv.traffic_percent = max(0, min(100, percent))
                return True
        return False


# 全局单例
prompt_manager = PromptManager()
