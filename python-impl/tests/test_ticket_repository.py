"""TicketRepository 测试 — 使用 SQLite 内存库"""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from db.models import Base
from db.repository.ticket_repository import TicketRepository, AuditRepository


@pytest.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as s:
        yield s
    await engine.dispose()


@pytest.mark.asyncio
async def test_create_ticket(session: AsyncSession):
    repo = TicketRepository(session)
    ticket = await repo.create_ticket(
        ticket_type="refund",
        priority="high",
        summary="退款申请",
        details="用户要求退款",
        user_id="user-001",
    )
    assert ticket["ticket_id"].startswith("TK-")
    assert ticket["type"] == "refund"
    assert ticket["priority"] == "high"
    assert ticket["status"] == "created"
    assert ticket["user_id"] == "user-001"
    await session.commit()


@pytest.mark.asyncio
async def test_query_ticket(session: AsyncSession):
    repo = TicketRepository(session)
    created = await repo.create_ticket(ticket_type="general", summary="测试", user_id="u1")
    await session.commit()

    found = await repo.query(created["ticket_id"])
    assert found is not None
    assert found["ticket_id"] == created["ticket_id"]
    assert found["summary"] == "测试"


@pytest.mark.asyncio
async def test_query_by_user(session: AsyncSession):
    repo = TicketRepository(session)
    await repo.create_ticket(summary="t1", user_id="u1")
    await repo.create_ticket(summary="t2", user_id="u1")
    await repo.create_ticket(summary="t3", user_id="u2")
    await session.commit()

    results = await repo.query_by_user("u1")
    assert len(results) == 2


@pytest.mark.asyncio
async def test_update_status(session: AsyncSession):
    repo = TicketRepository(session)
    created = await repo.create_ticket(summary="t", user_id="u1")
    await session.commit()

    updated = await repo.update_status(created["ticket_id"], "resolved")
    assert updated is not None
    assert updated["status"] == "resolved"


@pytest.mark.asyncio
async def test_query_nonexistent_returns_none(session: AsyncSession):
    repo = TicketRepository(session)
    result = await repo.query("TK-NONEXISTENT")
    assert result is None


@pytest.mark.asyncio
async def test_audit_log(session: AsyncSession):
    repo = AuditRepository(session)
    await repo.log(action="login", user_id="u1", session_id="s1", detail="用户登录")
    await session.commit()

    logs = await repo.query_recent(limit=10)
    assert len(logs) == 1
    assert logs[0]["action"] == "login"
    assert logs[0]["user_id"] == "u1"
