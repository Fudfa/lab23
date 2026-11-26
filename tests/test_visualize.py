from struct import unpack

import pytest

from app.models import Tag, Todo
from app.visualize import counts_by_tag

pytest_plugins = ["tests.stand_a"]
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_chart_and_table_update_after_adding_tasks(client, db_session):
    empty = await client.get("/visualize.png")
    assert empty.status_code == 200
    assert empty.headers["content-type"] == "image/png"
    assert empty.headers["cache-control"] == "no-store"
    assert empty.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert unpack(">II", empty.content[16:24]) == (1200, 700)

    db_session.add_all(
        [
            Todo(title="Первая", tag=Tag.STUDY),
            Todo(title="Вторая", tag=Tag.STUDY),
            Todo(title="Личная", tag=Tag.PERSONAL),
        ]
    )
    await db_session.commit()
    assert await counts_by_tag(db_session) == {Tag.STUDY: 2, Tag.PERSONAL: 1, Tag.PLANS: 0}

    chart = await client.get("/visualize.png")
    assert chart.status_code == 200
    assert chart.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert chart.content != empty.content
    page = await client.get("/visualize")
    assert page.status_code == 200
    assert 'alt="Задачи по тегам: учёба — 2, личное — 1, планы — 0"' in page.text
    assert 'scope="row">учёба</th><td>2</td>' in page.text
    assert 'scope="row">планы</th><td>0</td>' in page.text
