import asyncio
import random
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app import generator
from app.models import Source, Tag, Todo


def seeded(seed):
    return random.Random(seed)  # noqa: S311 — тестовые данные с seed, не криптография


async def all_todos(db_session):
    return (await db_session.scalars(select(Todo).order_by(Todo.id))).all()


async def count_todos(db_session):
    return await db_session.scalar(select(func.count()).select_from(Todo))


@pytest.mark.anyio
async def test_generate_todos_keeps_invariants(db_session):
    started = datetime.now(UTC)
    created = await generator.generate_todos(db_session, 200, rng=seeded(42))
    todos = await all_todos(db_session)
    finished = datetime.now(UTC)
    assert created == len(todos) == 200
    for todo in todos:
        assert todo.source == Source.GENERATED
        assert todo.author_id is None
        assert todo.title.rsplit(" #", 1)[0] in generator.TITLES
        assert started - generator.PERIOD <= todo.created_at <= finished
        assert todo.completed == (todo.closed_at is not None)
        if todo.closed_at is not None:
            assert todo.created_at <= todo.closed_at <= finished
    assert {todo.tag for todo in todos} == set(Tag)
    assert 30 <= sum(todo.completed for todo in todos) <= 90  # около 30 % из 200
    assert len(generator.TITLES) >= 30


@pytest.mark.anyio
async def test_generate_todos_is_reproducible_with_seed(db_session):
    await generator.generate_todos(db_session, 20, rng=seeded(7))
    await generator.generate_todos(db_session, 20, rng=seeded(7))
    todos = await all_todos(db_session)
    first, second = todos[:20], todos[20:]
    assert [(t.title, t.tag, t.completed) for t in first] == [
        (t.title, t.tag, t.completed) for t in second
    ]


@pytest.mark.anyio
@pytest.mark.parametrize("count", [1, 5, 1000])
async def test_generate_endpoint_creates_todos_of_user(auth_client, db_session, user, count):
    response = await auth_client.post("/generate", params={"count": count})
    assert response.status_code == 201
    assert response.json() == {"created": count}
    todos = await all_todos(db_session)
    assert len(todos) == count
    assert {todo.author_id for todo in todos} == {user.id}
    assert {todo.source for todo in todos} == {Source.GENERATED}


@pytest.mark.anyio
async def test_generate_endpoint_reads_form_and_default(auth_client, db_session):
    assert (await auth_client.post("/generate", data={"count": "3"})).json() == {"created": 3}
    assert (await auth_client.post("/generate")).json() == {"created": 10}
    assert await count_todos(db_session) == 13


@pytest.mark.anyio
async def test_generate_requires_login(client, db_session):
    response = await client.post("/generate", params={"count": 5})
    assert response.status_code == 401
    assert await count_todos(db_session) == 0


@pytest.mark.anyio
@pytest.mark.parametrize("value", ["0", "1001", "abc"])
async def test_generate_rejects_bad_count(auth_client, db_session, value):
    by_query = await auth_client.post("/generate", params={"count": value})
    by_form = await auth_client.post("/generate", data={"count": value})
    assert by_query.status_code == by_form.status_code == 422
    assert await count_todos(db_session) == 0


@pytest.mark.anyio
async def test_source_badge_in_list_and_on_todo_page(auth_client, db_session):
    await auth_client.post("/generate", params={"count": 1})
    (todo,) = await all_todos(db_session)
    badge = '<span class="badge badge--source">generated</span>'
    assert badge in (await auth_client.get("/list")).text
    assert badge in (await auth_client.get(f"/todos/{todo.id}")).text


@pytest.mark.anyio
async def test_generator_page_is_in_footer(client):
    response = await client.get("/generator")
    assert response.status_code == 200
    assert 'action="/generate" data-method="POST" data-next="/list"' in response.text
    assert '<a href="/generator">Генератор</a>' in response.text
    assert '<h1 id="generator-title">Генератор задач</h1>' in response.text


async def _pop_todos(engine):
    """Забрать и удалить задачи, которые CLI закоммитил мимо транзакции теста."""
    async with engine.begin() as conn:
        rows = (await conn.execute(delete(Todo).returning(Todo.source, Todo.author_id))).all()
    await engine.dispose()
    return rows


def test_cli_creates_todos_without_author(monkeypatch, capsys, database_url):
    engine = create_async_engine(database_url, poolclass=NullPool)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(generator, "SessionLocal", maker)
    try:
        generator.main(["5"])
    finally:
        rows = asyncio.run(_pop_todos(engine))
    assert capsys.readouterr().out.strip() == "Создано 5 задач"
    assert len(rows) == 5
    assert all(source == Source.GENERATED and author is None for source, author in rows)


@pytest.mark.parametrize("argv", [["0"], ["1001"], ["abc"]])
def test_cli_rejects_bad_count(argv, capsys):
    with pytest.raises(SystemExit) as exit_info:
        generator.main(argv)
    assert exit_info.value.code == 2
    assert "count" in capsys.readouterr().err
