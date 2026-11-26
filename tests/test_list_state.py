from datetime import UTC, datetime
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest

from app.models import Tag, Todo

pytest_plugins = ["tests.stand_a"]
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_list_preserves_params_on_edit_and_navigation(auth_client, db_session):
    db_session.add_all(
        Todo(title=f"Задача {index}", tag=Tag.STUDY, created_at=datetime(2026, 1, 1, tzinfo=UTC))
        for index in range(16)
    )
    await db_session.commit()
    query = "page=3&limit=5&tag=учёба&tag=личное&date_from=2026-01-01"
    response = await auth_client.get(f"/list?{query}")
    html = unescape(response.text)
    edit_link = next(part.split('"', 1)[0] for part in html.split('href="') if "?next=" in part)
    next_url = parse_qs(urlsplit(edit_link).query)["next"][0]
    assert next_url == response.request.url.raw_path.decode()
    assert "page=2" in html
    assert html.count('type="hidden" name="tag" value=') == 2
    edit = await auth_client.get(edit_link)
    assert f'data-next="{next_url}"' in unescape(edit.text)
    assert f'href="{next_url}">К списку' in unescape(edit.text)


async def test_external_return_target_is_ignored(client, db_session):
    todo = Todo(title="Задача")
    db_session.add(todo)
    await db_session.commit()
    response = await client.get(f"/todos/{todo.id}", params={"next": "https://evil.com"})
    assert response.status_code == 200
    assert 'data-next="/list"' in response.text
