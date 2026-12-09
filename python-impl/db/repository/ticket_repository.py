"""
Ticket / Audit 仓储 — 封装数据库操作
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import datetime
from typing import Any

from sqlalchemy import select, desc, delete
from sqlalchemy.ext.asyncio import AsyncSession

from db.models import TicketModel, AuditLogModel
from db.session import get_session


class TicketRepository:
    """工单仓储"""

    def __init__(self, session: AsyncSession):
        self._session = session

    @classmethod
    async def create(cls) -> AsyncGenerator["TicketRepository", None]:
        """工厂：自动获取 session"""
        async for session in get_session():
            yield cls(session)

    async def create_ticket(
        self,
        ticket_type: str = "general",
        priority: str = "medium",
        summary: str = "",
        details: str = "",
        user_id: str = "anonymous",
        session_id: str | None = None,
        external_id: str | None = None,
    ) -> dict[str, Any]:
        """创建工单"""
        now = datetime.utcnow()
        ticket = TicketModel(
            external_id=external_id,
            type=ticket_type,
            priority=priority,
            status="created",
            summary=summary[:512],
            details=details,
            user_id=user_id,
            session_id=session_id,
            created_at=now,
            updated_at=now,
        )
        self._session.add(ticket)
        await self._session.flush()
        await self._session.refresh(ticket)
        return self._to_dict(ticket)

    async def query(self, ticket_id: str) -> dict[str, Any] | None:
        """按 ID 查询"""
        result = await self._session.execute(
            select(TicketModel).where(
                (TicketModel.id == ticket_id) | (TicketModel.external_id == ticket_id)
            )
        )
        ticket = result.scalar_one_or_none()
        return self._to_dict(ticket) if ticket else None

    async def query_by_user(self, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        """按用户查询"""
        result = await self._session.execute(
            select(TicketModel)
            .where(TicketModel.user_id == user_id)
            .order_by(desc(TicketModel.created_at))
            .limit(limit)
        )
        return [self._to_dict(t) for t in result.scalars().all()]

    async def update_status(self, ticket_id: str, status: str) -> dict[str, Any] | None:
        """更新状态"""
        result = await self._session.execute(
            select(TicketModel).where(
                (TicketModel.id == ticket_id) | (TicketModel.external_id == ticket_id)
            )
        )
        ticket = result.scalar_one_or_none()
        if ticket:
            ticket.status = status
            ticket.updated_at = datetime.utcnow()
            await self._session.flush()
            await self._session.refresh(ticket)
        return self._to_dict(ticket) if ticket else None

    @staticmethod
    def _to_dict(ticket: TicketModel) -> dict[str, Any]:
        return {
            "ticket_id": ticket.id,
            "external_id": ticket.external_id,
            "type": ticket.type,
            "priority": ticket.priority,
            "status": ticket.status,
            "summary": ticket.summary,
            "details": ticket.details,
            "user_id": ticket.user_id,
            "session_id": ticket.session_id,
            "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
            "updated_at": ticket.updated_at.isoformat() if ticket.updated_at else None,
        }


class AuditRepository:
    """审计日志仓储"""

    def __init__(self, session: AsyncSession):
        self._session = session

    @classmethod
    async def create(cls) -> AsyncGenerator["AuditRepository", None]:
        async for session in get_session():
            yield cls(session)

    async def log(
        self,
        action: str,
        user_id: str | None = None,
        session_id: str | None = None,
        resource: str | None = None,
        detail: str | None = None,
        ip_address: str | None = None,
    ) -> None:
        """记录审计日志"""
        entry = AuditLogModel(
            action=action,
            user_id=user_id,
            session_id=session_id,
            resource=resource,
            detail=detail,
            ip_address=ip_address,
        )
        self._session.add(entry)
        await self._session.flush()
        await self._session.commit()

    async def delete_all(self) -> int:
        """删除全部审计日志，返回删除条数"""
        result = await self._session.execute(delete(AuditLogModel))
        await self._session.commit()
        return int(result.rowcount or 0)

    async def query_recent(
        self,
        limit: int = 50,
        user_id: str | None = None,
        action: str | None = None,
        resource_contains: str | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """查询最近日志（支持用户/方法/资源过滤）"""
        stmt = select(AuditLogModel).order_by(desc(AuditLogModel.created_at))
        if user_id:
            stmt = stmt.where(AuditLogModel.user_id == user_id)
        if action:
            # 兼容旧数据 action=POST:/api/... 与新数据 action=POST
            stmt = stmt.where(AuditLogModel.action.startswith(action))
        if resource_contains:
            stmt = stmt.where(AuditLogModel.resource.contains(resource_contains))
        stmt = stmt.offset(max(0, offset)).limit(limit)
        result = await self._session.execute(stmt)
        return [
            {
                "id": log.id,
                "user_id": log.user_id,
                "session_id": log.session_id,
                "action": log.action,
                "resource": log.resource,
                "detail": log.detail,
                "ip_address": log.ip_address,
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log in result.scalars().all()
        ]

    async def count_logs(
        self,
        user_id: str | None = None,
        action: str | None = None,
        resource_contains: str | None = None,
    ) -> int:
        from sqlalchemy import func as sa_func
        stmt = select(sa_func.count()).select_from(AuditLogModel)
        if user_id:
            stmt = stmt.where(AuditLogModel.user_id == user_id)
        if action:
            stmt = stmt.where(AuditLogModel.action.startswith(action))
        if resource_contains:
            stmt = stmt.where(AuditLogModel.resource.contains(resource_contains))
        result = await self._session.execute(stmt)
        return int(result.scalar_one() or 0)
