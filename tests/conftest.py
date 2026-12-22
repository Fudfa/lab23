"""Фикстуры тестов по контракту SPEC §12.3. Приложение импортируется внутри фикстур: e2e-образ его не содержит."""

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncIterator, Callable, Coroutine
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"


async def _create_database(url: str) -> None:
    from sqlalchemy import make_url, text
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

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
def database_url() -> str:
    """Тестовая БД todo_test: создаётся, если её нет, миграции применяются один раз за прогон."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.fail("TEST_DATABASE_URL не задана: тесты не запускаются на рабочей БД")
    from tests.helpers import ensure_separate_database

    try:
        ensure_separate_database(url, os.environ.get("DATABASE_URL"))
    except ValueError as error:
        pytest.exit(str(error), returncode=4)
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
async def db_session(database_url: str) -> AsyncIterator[Any]:
    """Одна транзакция на тест: commit приложения закрывает savepoint, после теста всё откатывается."""
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool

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
def app(db_session: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from app.config import settings
    from app.db import get_session
    from app.javaapp import get_java_client
    from app.main import create_app

    # Тесты ходят по http: COOKIE_SECURE=true из .env (для ngrok) потерял бы cookie входа.
    monkeypatch.setattr(settings, "cookie_secure", False)
    application = create_app()

    async def session_override() -> AsyncIterator[Any]:
        yield db_session

    application.dependency_overrides[get_session] = session_override
    application.dependency_overrides[get_java_client] = empty_java_catalog
    return application


async def empty_java_catalog() -> AsyncIterator[Any]:
    """Java-приложение без сети: пустой каталог. Тесты страницы /java ставят свой MockTransport."""
    import httpx

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"total": 0, "page": 1, "limit": 10, "items": []})

    async with httpx.AsyncClient(
        base_url="http://java-app", transport=httpx.MockTransport(handler)
    ) as http:
        yield http


@pytest.fixture
async def client(app: Any) -> AsyncIterator[Any]:
    from httpx import ASGITransport, AsyncClient

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


@pytest.fixture
async def user(db_session: Any) -> Any:
    """Пользователь tester с паролем tester-pass."""
    from app.auth import password_hash
    from app.models import User

    entity = User(username="tester", password_hash=password_hash.hash("tester-pass"))
    db_session.add(entity)
    await db_session.commit()
    return entity


@pytest.fixture
async def auth_client(app: Any, user: Any) -> AsyncIterator[Any]:
    """Отдельный клиент с cookie входа user: анонимный client остаётся анонимным."""
    from httpx import ASGITransport, AsyncClient

    from app.auth import COOKIE, create_access_token

    cookies = {COOKIE: create_access_token(user.username)}
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", cookies=cookies
    ) as http:
        yield http


@pytest.fixture
def todo_factory(db_session: Any) -> Callable[..., Coroutine[Any, Any, Any]]:
    async def create(
        title: str,
        tag: Any = None,
        completed: bool = False,
        created_at: datetime | None = None,
    ) -> Any:
        from datetime import UTC

        from app.models import Tag, Todo

        created = created_at or datetime.now(UTC)
        todo = Todo(
            title=title,
            tag=tag or Tag.PLANS,
            completed=completed,
            created_at=created,
            closed_at=created if completed else None,
        )
        db_session.add(todo)
        await db_session.commit()
        return todo

    return create


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """tmp_path вместо settings.data_dir, с подпапками uploads/ и imports/."""
    from app.config import settings

    (tmp_path / "uploads").mkdir()
    (tmp_path / "imports").mkdir()
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    return tmp_path
