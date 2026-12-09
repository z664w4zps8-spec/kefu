"""
数据库会话管理 — SQLAlchemy async engine + session factory
"""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from db.models import Base


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "sqlite+aiosqlite:///./data/smart_cs.db",
)

engine = None
async_session_factory = None


async def init_db(database_url: str | None = None) -> None:
    """初始化数据库引擎和表结构"""
    global engine, async_session_factory

    url = database_url or DATABASE_URL
    engine_kwargs = {}

    # PostgreSQL 特定配置
    if url.startswith("postgresql"):
        engine_kwargs["pool_size"] = int(os.getenv("DB_POOL_SIZE", "10"))
        engine_kwargs["max_overflow"] = int(os.getenv("DB_MAX_OVERFLOW", "20"))
        engine_kwargs["pool_pre_ping"] = True

    engine = create_async_engine(url, echo=os.getenv("DB_ECHO", "false").lower() == "true", **engine_kwargs)
    async_session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    # 自动创建表（生产环境建议用 Alembic）
    if os.getenv("DB_AUTO_CREATE", "true").lower() == "true":
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)


async def close_db() -> None:
    """关闭数据库连接"""
    global engine
    if engine is not None:
        await engine.dispose()
        engine = None


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """获取数据库会话（FastAPI 依赖注入用）"""
    if async_session_factory is None:
        await init_db()
    async with async_session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
