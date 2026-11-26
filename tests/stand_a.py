"""Временный тестовый стенд потока A: фикстуры по контракту SPEC §12.3.

Фикстуры conftest.py имеют приоритет над этим плагином, так что после D1 тесты перейдут на них сами.
"""

# shortcut: повторяет будущий tests/conftest.py из D1, после merge D1 удалить файл и строки pytest_plugins

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.auth import COOKIE, create_access_token, password_hash
from app.db import get_session
from app.main import create_app
from app.models import User

ROOT = Path(__file__).resolve().parents[1]


async def _create_database(url: str) -> None:
    name = make_url(url).database
    admin = create_async_engine(
        make_url(url).set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    async with admin.connect() as conn:
        exists = await conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": name}
        )
        if not exists:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
    await admin.dispose()


@pytest.fixture(scope="session")
def database_url():
    """БД todo_test: создаётся, если её нет, миграции — один раз за прогон."""
    url = os.environ["TEST_DATABASE_URL"]
    asyncio.run(_create_database(url))
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env={**os.environ, "DATABASE_URL": url},
        check=True,
        capture_output=True,
    )
    return url


@pytest.fixture
async def db_session(database_url):
    """Транзакция на тест: commit приложения закрывает savepoint, после теста всё откатывается."""
    engine = create_async_engine(database_url, poolclass=NullPool)
    async with engine.connect() as conn:
        await conn.begin()
        async with AsyncSession(
            bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
        ) as session:
            yield session
        await conn.rollback()
    await engine.dispose()


@pytest.fixture
def app(db_session):
    app = create_app()

    async def session_override():
        yield db_session

    app.dependency_overrides[get_session] = session_override
    return app


@pytest.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


@pytest.fixture
async def user(db_session):
    user = User(username="tester", password_hash=password_hash.hash("tester-pass"))
    db_session.add(user)
    await db_session.commit()
    return user


@pytest.fixture
async def auth_client(app, user):
    cookies = {COOKIE: create_access_token(user.username)}
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", cookies=cookies
    ) as client:
        yield client
