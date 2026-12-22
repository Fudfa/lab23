"""Изоляция тестов: данные и файлы одного теста не видны следующему, порядок не важен (pytest-randomly)."""

from pathlib import Path

import pytest
from sqlalchemy import func, select

from tests.helpers import ensure_separate_database


async def _count(db_session, model) -> int:
    return await db_session.scalar(select(func.count()).select_from(model))


@pytest.mark.anyio
async def test_db_starts_empty_and_fills_first(db_session, todo_factory):
    from app.models import Todo

    assert await _count(db_session, Todo) == 0
    await todo_factory(title="данные первого теста")
    assert await _count(db_session, Todo) == 1


@pytest.mark.anyio
async def test_db_starts_empty_and_fills_second(db_session, todo_factory):
    from app.models import Todo

    assert await _count(db_session, Todo) == 0
    await todo_factory(title="данные второго теста")
    assert await _count(db_session, Todo) == 1


def test_data_dir_starts_empty_and_fills_first(data_dir: Path):
    assert not any((data_dir / "uploads").iterdir())
    (data_dir / "uploads" / "первый.txt").write_text("x")


def test_data_dir_starts_empty_and_fills_second(data_dir: Path):
    assert not any((data_dir / "uploads").iterdir())
    (data_dir / "uploads" / "второй.txt").write_text("x")


WORKING = "postgresql+asyncpg://todo:s3cret@db:5432/todo"


@pytest.mark.parametrize("test_url", [WORKING, "postgresql+asyncpg://x:y@127.0.0.1/todo"])
def test_working_database_is_rejected_as_test_target(test_url):
    with pytest.raises(ValueError, match="todo") as error:
        ensure_separate_database(test_url, WORKING)
    assert "s3cret" not in str(error.value)


@pytest.mark.parametrize("working", [WORKING, None, ""])
def test_separate_test_database_is_accepted(working):
    ensure_separate_database(WORKING + "_test", working)
