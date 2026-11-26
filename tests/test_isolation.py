"""Изоляция тестов: данные и файлы одного теста не видны следующему, порядок не важен (pytest-randomly)."""

from pathlib import Path

import pytest
from sqlalchemy import func, select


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
