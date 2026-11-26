import pytest

from app.team import TEAM

pytest_plugins = ["tests.stand_a"]
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_home_shows_the_team(client):
    response = await client.get("/")
    assert response.status_code == 200
    assert response.text.count('<article class="card">') == 4
    for member in TEAM:
        assert member.full_name in response.text
        assert member.stream in response.text
        assert member.role in response.text
        for code, title in member.done:
            assert f"{code} · {title}" in response.text
