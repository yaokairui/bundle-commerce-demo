from __future__ import annotations

import os
from pathlib import Path
import tempfile

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.cache import MemoryCache, reset_cache
from app.db import Base, build_engine, get_db
from app.main import create_app
from app.scripts.seed import seed_database


@pytest_asyncio.fixture
async def test_db_path(tmp_path: Path) -> str:
    db_file = tmp_path / "test_mall.db"
    return f"sqlite+aiosqlite:///{db_file}"


@pytest_asyncio.fixture
async def session_factory(test_db_path: str):
    engine = build_engine(test_db_path)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    async with factory() as session:
        await seed_database(session)

    reset_cache(MemoryCache())
    yield factory
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(session_factory):
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(session_factory, monkeypatch):
    monkeypatch.setenv("ENABLE_SCHEDULER", "false")
    from app.config import get_settings

    get_settings.cache_clear()
    app = create_app()

    async def _override_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    get_settings.cache_clear()
