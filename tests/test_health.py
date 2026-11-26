from contextlib import nullcontext

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app import main
from app.config import settings
from app.models import User

pytest_plugins = ["tests.stand_a"]
pytestmark = pytest.mark.anyio


async def test_healthz():
    async with AsyncClient(
        transport=ASGITransport(app=main.create_app()), base_url="http://test"
    ) as client:
        response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_lifespan_creates_data_dirs_and_default_user(tmp_path, monkeypatch, db_session):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(main, "SessionLocal", lambda: nullcontext(db_session))
    async with main.lifespan(main.create_app()):
        pass
    assert (tmp_path / "uploads").is_dir()
    assert (tmp_path / "imports").is_dir()
    assert await db_session.scalar(select(User.id).where(User.username == "user"))
