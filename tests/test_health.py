import pytest
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.main import create_app, lifespan

pytestmark = pytest.mark.anyio


async def test_healthz():
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://test"
    ) as client:
        response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_lifespan_creates_data_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    async with lifespan(create_app()):
        pass
    assert (tmp_path / "uploads").is_dir()
    assert (tmp_path / "imports").is_dir()
