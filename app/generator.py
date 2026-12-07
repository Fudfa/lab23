"""Генератор задач: одна функция для CLI, ручки и страницы (SPEC §9 A4)."""

import argparse
import asyncio
import random
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Form, Query, Request, status
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import CurrentUser
from app.db import SessionDep, SessionLocal, engine
from app.models import Source, Tag, Todo
from app.web import templates

COUNT_MAX = 1000
DEFAULT_COUNT = 10
PERIOD = timedelta(days=60)
COMPLETED_SHARE = 0.3
TITLES = (
    "Прочитать главу учебника",
    "Сделать домашнее задание по матанализу",
    "Подготовиться к коллоквиуму",
    "Написать отчёт по лабораторной",
    "Повторить конспект лекции",
    "Решить задачи из сборника",
    "Сдать курсовую на проверку",
    "Записаться на консультацию",
    "Разобрать билеты к экзамену",
    "Посмотреть запись вебинара",
    "Купить продукты",
    "Позвонить родителям",
    "Оплатить интернет",
    "Сходить в спортзал",
    "Убраться в комнате",
    "Записаться к врачу",
    "Починить велосипед",
    "Постирать вещи",
    "Приготовить ужин",
    "Полить цветы",
    "Спланировать отпуск",
    "Выучить 20 новых слов",
    "Прочитать книгу из списка",
    "Начать пет-проект",
    "Обновить резюме",
    "Составить бюджет на месяц",
    "Пройти онлайн-курс по Python",
    "Разобраться с Docker Compose",
    "Сходить на митап",
    "Навести порядок в заметках",
    "Настроить резервное копирование",
    "Написать пост в блог",
)

router = APIRouter()


async def generate_todos(
    session: AsyncSession,
    count: int,
    *,
    author_id: int | None = None,
    rng: random.Random | None = None,
) -> int:
    rng = rng or random.Random()  # noqa: S311 — тестовые данные, не криптография
    now = datetime.now(UTC)
    todos = []
    for number in range(1, count + 1):
        created_at = now - PERIOD * rng.random()
        completed = rng.random() < COMPLETED_SHARE
        todos.append(
            Todo(
                title=f"{rng.choice(TITLES)} #{number}",
                tag=rng.choice(list(Tag)),
                source=Source.GENERATED,
                created_at=created_at,
                completed=completed,
                closed_at=created_at + (now - created_at) * rng.random() if completed else None,
                author_id=author_id,
            )
        )
    session.add_all(todos)
    await session.commit()
    return count


@router.post("/generate", status_code=status.HTTP_201_CREATED)
async def generate(
    session: SessionDep,
    user: CurrentUser,
    count: Annotated[int | None, Query(ge=1, le=COUNT_MAX)] = None,
    form_count: Annotated[int | None, Form(alias="count", ge=1, le=COUNT_MAX)] = None,
) -> dict[str, int]:
    """count из query (ТЗ: /generate?count=N) или из тела: app.js шлёт поля формы телом."""
    created = await generate_todos(session, count or form_count or DEFAULT_COUNT, author_id=user.id)
    return {"created": created}


@router.get("/generator", response_class=HTMLResponse)
async def generator_page(request: Request) -> HTMLResponse:
    context = {"count_max": COUNT_MAX, "count_default": DEFAULT_COUNT}
    return templates.TemplateResponse(request, "generator/index.html", context)


async def _generate(count: int) -> int:
    try:
        async with SessionLocal() as session:
            return await generate_todos(session, count)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> None:
    """Скрипт генерации из ТЗ: python -m app.generator [count]."""
    parser = argparse.ArgumentParser(
        prog="python -m app.generator", description="Создать тестовые задачи со случайными тегами"
    )
    parser.add_argument(
        "count",
        nargs="?",
        type=int,
        default=DEFAULT_COUNT,
        help=f"сколько задач создать: от 1 до {COUNT_MAX}, по умолчанию {DEFAULT_COUNT}",
    )
    count = parser.parse_args(argv).count
    if not 1 <= count <= COUNT_MAX:
        parser.error(f"count должен быть от 1 до {COUNT_MAX}")
    print(f"Создано {asyncio.run(_generate(count))} задач")


if __name__ == "__main__":
    main()
