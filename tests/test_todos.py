from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.models import Source, Tag, Todo

pytestmark = pytest.mark.anyio


async def test_list_paginates(client, db_session):
    db_session.add_all(Todo(title=f"Запись {index:02d}") for index in range(11))
    await db_session.commit()
    first = await client.get("/list")
    assert first.status_code == 200
    assert "Страница 1 из 2" in first.text
    assert first.text.index("Запись 10") < first.text.index("Запись 01")
    assert "Запись 00" not in first.text
    last = await client.get("/list?page=2")
    assert "Запись 00" in last.text
    assert "Запись 01" not in last.text
    redirect = await client.get("/list?limit=10&page=3")
    assert redirect.status_code == 303
    assert redirect.headers["location"] == "/list?limit=10&page=2"


async def test_empty_list(client):
    response = await client.get("/list")
    assert response.status_code == 200
    assert "Задач пока нет" in response.text
    assert "Добавить задачу" not in response.text


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "page=0"])
async def test_invalid_list_query(client, query):
    assert (await client.get(f"/list?{query}")).status_code == 422


async def test_create(auth_client, db_session, user):
    start = datetime.now(UTC)
    response = await auth_client.post(
        "/todos", data={"title": " Задача ", "details": "Детали", "tag": "учёба"}
    )
    assert response.status_code == 201
    todo = await db_session.scalar(select(Todo))
    assert response.headers["location"] == f"/todos/{todo.id}"
    assert (todo.title, todo.details, todo.tag) == ("Задача", "Детали", Tag.STUDY)
    assert (todo.source, todo.author_id) == (Source.CREATED, user.id)
    assert start <= todo.created_at <= datetime.now(UTC)


@pytest.mark.parametrize(
    ("data", "status"),
    [
        ({"title": ""}, 400),
        ({"title": "  "}, 400),
        ({"title": "a" * 501}, 422),
        ({"title": "Задача", "details": "a" * 5001}, 422),
        ({"title": "Задача", "tag": "нет"}, 422),
    ],
)
async def test_invalid_create(auth_client, db_session, data, status):
    assert (await auth_client.post("/todos", data=data)).status_code == status
    assert await db_session.scalar(select(Todo.id)) is None


async def test_edit_and_completion(auth_client, db_session):
    todo = Todo(title="Исходная задача", details="Исходные детали")
    db_session.add(todo)
    await db_session.commit()
    path = f"/todos/{todo.id}"
    form = await auth_client.get(path)
    assert form.status_code == 200
    assert "Исходные детали" in form.text
    data = {
        "title": "Новая задача",
        "details": "Новые детали",
        "tag": "личное",
        "completed": "true",
    }
    assert (await auth_client.put(path, data=data)).status_code == 204
    await db_session.refresh(todo)
    closed_at = todo.closed_at
    assert closed_at is not None
    assert (todo.title, todo.details, todo.tag, todo.completed) == (
        "Новая задача",
        "Новые детали",
        Tag.PERSONAL,
        True,
    )
    assert (await auth_client.put(path, data=data)).status_code == 204
    await db_session.refresh(todo)
    assert todo.closed_at == closed_at
    assert (await auth_client.patch(path, data={"completed": "false"})).status_code == 204
    await db_session.refresh(todo)
    assert todo.closed_at is None
    assert not todo.completed
    assert todo.title == "Новая задача"


@pytest.mark.parametrize(
    ("method", "data"),
    [
        ("GET", None),
        ("PUT", {"title": "Задача"}),
        ("PATCH", {"completed": "true"}),
        ("DELETE", None),
    ],
)
async def test_missing_todo(auth_client, method, data):
    response = await auth_client.request(method, "/todos/1", data=data)
    assert response.status_code == 404
    assert response.json()["detail"] == "Задача не найдена"


async def test_delete_one_and_page(auth_client, db_session):
    todos = [Todo(title=title) for title in ("Одна", "Две", "Три", "Четыре")]
    db_session.add_all(todos)
    await db_session.commit()
    first, second, third, keep = [todo.id for todo in todos]
    assert (await auth_client.delete(f"/todos/{first}")).status_code == 204
    response = await auth_client.delete("/todos", params={"ids": [second, third, third]})
    assert response.status_code == 200
    assert response.json() == {"deleted": 2}
    assert (await db_session.scalars(select(Todo.id))).all() == [keep]


@pytest.mark.parametrize("params", [{}, {"ids": [0]}, {"ids": ["x"]}])
async def test_invalid_delete_page(auth_client, params):
    assert (await auth_client.delete("/todos", params=params)).status_code == 422


@pytest.mark.parametrize(
    ("source", "has_author"), [(Source.CREATED, True), (Source.GENERATED, False)]
)
async def test_list_and_edit_show_task_origin(client, db_session, user, source, has_author):
    todo = Todo(
        title="Задача с источником", source=source, author_id=user.id if has_author else None
    )
    db_session.add(todo)
    await db_session.commit()

    author = user.username if has_author else "—"
    badge = f'<span class="badge badge--source">{source.value}</span>'
    listing = await client.get("/list")
    assert listing.status_code == 200
    assert f"<span>автор {author}</span>" in listing.text
    assert badge in listing.text

    detail = await client.get(f"/todos/{todo.id}")
    assert detail.status_code == 200
    assert f"Автор: {author} · Источник: {badge}" in detail.text
