from typing import NamedTuple

from fastapi import APIRouter, Request, Response

from app.web import templates

router = APIRouter()


class Member(NamedTuple):
    number: int
    full_name: str
    stream: str
    role: str
    done: tuple[tuple[str, str], ...]


TEAM = (
    Member(
        1,
        "Плечов Егор",
        "A — платформа и доступ",
        "Руководитель",
        (
            ("A1", "Каркас приложения и схема БД"),
            ("A2", "Вход и защита изменений"),
            ("A3", "Регистрация"),
            ("A4", "Генератор задач"),
        ),
    ),
    Member(
        2,
        "Арзамасцев Владимир",
        "B — обмен данными",
        "Разработчик",
        (
            ("B1", "Проверки CI"),
            ("B2", "Экспорт Excel"),
            ("B3", "Импорт Excel и журнал"),
            ("B4", "Импорт issues из GitLab"),
        ),
    ),
    Member(
        3,
        "Ионов Владислав",
        "C — список задач",
        "Разработчик",
        (
            ("C1", "Список и редактирование задач"),
            ("C2", "Главная страница команды"),
            ("C3", "Состояние списка в URL"),
            ("C4", "Фильтры по тегам и датам"),
            ("C5", "Массовое удаление и даты задач"),
            ("C6", "Визуализация задач по тегам"),
        ),
    ),
    Member(
        4,
        "Емельянов Артем",
        "D — интерфейс и медиа",
        "Разработчик",
        (
            ("D1", "Тестовый стенд и e2e"),
            ("D2", "Оформление и общий layout"),
            ("D3", "Картинки задач"),
            ("D4", "Telegram-бот и mini app"),
            ("D5", "Java-приложение"),
        ),
    ),
)


@router.get("/")
async def index(request: Request) -> Response:
    return templates.TemplateResponse(request, "team/index.html", {"team": TEAM})
