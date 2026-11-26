from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.models import Todo

pytest_plugins = ["tests.stand_a"]
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_range_delete_keeps_other_rows_and_reports_actual_count(auth_client, db_session):
    db_session.add_all(Todo(id=index, title=f"Задача {index}") for index in (4, 5, 6, 7, 8, 10))
    await db_session.commit()
    inclusive = await auth_client.delete("/todos?id_from=5&id_to=7")
    assert inclusive.status_code == 200
    assert inclusive.json() == {"deleted": 3}
    with_gap = await auth_client.delete("/todos?id_from=8&id_to=10")
    assert with_gap.status_code == 200
    assert with_gap.json() == {"deleted": 2}
    assert (await db_session.scalars(select(Todo.id))).all() == [4]


async def test_delete_all_requires_login_and_ignores_filters(client, auth_client, db_session):
    db_session.add(Todo(title="Удалить"))
    await db_session.commit()
    assert (await client.delete("/todos?all=true")).status_code == 401
    assert await db_session.scalar(select(Todo.id)) is not None
    response = await auth_client.delete("/todos?all=true")
    assert response.status_code == 200
    assert response.json() == {"deleted": 1}
    assert await db_session.scalar(select(Todo.id)) is None


@pytest.mark.parametrize(
    "query",
    [
        "",
        "all=false",
        "ids=5&all=true",
        "id_from=5",
        "id_from=7&id_to=5",
        "id_from=0&id_to=5",
        "ids=5&id_from=5&id_to=7",
        "all=true&id_from=1&id_to=10",
    ],
)
async def test_invalid_delete_modes_leave_rows_intact(auth_client, db_session, query):
    db_session.add(Todo(id=5, title="Оставить"))
    await db_session.commit()
    assert (await auth_client.delete(f"/todos?{query}")).status_code == 422
    assert await db_session.scalar(select(Todo.id)) == 5


async def test_edit_shows_task_dates(client, db_session):
    created = datetime(2026, 1, 1, 12, tzinfo=UTC)
    closed = datetime(2026, 1, 2, 12, tzinfo=UTC)
    todo = Todo(title="Задача", created_at=created, completed=True, closed_at=closed)
    db_session.add(todo)
    await db_session.commit()
    response = await client.get(f"/todos/{todo.id}")
    assert response.status_code == 200
    assert 'Создана: <time datetime="2026-01-01T12:00:00Z">' in response.text
    assert 'Выполнена: <time datetime="2026-01-02T12:00:00Z">' in response.text
