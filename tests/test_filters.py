from datetime import UTC, datetime

import pytest

from app.models import Tag, Todo

pytest_plugins = ["tests.stand_a"]
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def tagged_todos(db_session):
    moments = (
        ("До интервала", Tag.STUDY, datetime(2026, 1, 9, 23, 59, 59, tzinfo=UTC)),
        ("Начало интервала", Tag.PERSONAL, datetime(2026, 1, 10, tzinfo=UTC)),
        ("Конец интервала", Tag.STUDY, datetime(2026, 1, 10, 23, 59, 59, 999999, tzinfo=UTC)),
        ("После интервала", Tag.PLANS, datetime(2026, 1, 11, tzinfo=UTC)),
    )
    rows = [Todo(title=title, tag=tag, created_at=moment) for title, tag, moment in moments]
    db_session.add_all(rows)
    await db_session.commit()
    return rows


@pytest.mark.parametrize(
    ("params", "indices"),
    [
        ({}, {0, 1, 2, 3}),
        ({"tag": "учёба"}, {0, 2}),
        ({"tag": ["учёба", "личное"]}, {0, 1, 2}),
        ({"date_from": "2026-01-10"}, {1, 2, 3}),
        ({"date_to": "2026-01-10"}, {0, 1, 2}),
        ({"date_from": "2026-01-10", "date_to": "2026-01-10"}, {1, 2}),
        ({"tag": "учёба", "date_from": "2026-01-10", "date_to": "2026-01-10"}, {2}),
    ],
)
async def test_filters_use_utc_boundaries(client, tagged_todos, params, indices):
    response = await client.get("/list", params=params)
    assert response.status_code == 200
    assert f"Найдено: {len(indices)}" in response.text
    for index, todo in enumerate(tagged_todos):
        assert (todo.title in response.text) == (index in indices)


@pytest.mark.parametrize("params", [{"tag": "неизвестно"}, {"date_from": "2026-02-30"}])
async def test_invalid_filter(client, params):
    assert (await client.get("/list", params=params)).status_code == 422


async def test_reversed_dates(client, tagged_todos):
    response = await client.get(
        "/list", params={"date_from": "2026-01-11", "date_to": "2026-01-10"}
    )
    assert response.status_code == 200
    assert "Дата „от“ позже даты „до“" in response.text
    assert "Найдено: 0" in response.text
    assert all(todo.title not in response.text for todo in tagged_todos)


async def test_tag_link_and_filtered_pagination(client, tagged_todos):
    edit = await client.get(f"/todos/{tagged_todos[0].id}")
    assert "Все задачи с тегом «учёба»" in edit.text
    assert "%D1%83%D1%87%D1%91%D0%B1%D0%B0" in edit.text
    page = await client.get("/list", params={"limit": 1, "tag": "учёба"})
    assert "Страница 1 из 2" in page.text
    beyond = await client.get("/list", params={"limit": 1, "tag": "учёба", "page": 3})
    assert beyond.status_code == 303
    assert "page=2" in beyond.headers["location"]
