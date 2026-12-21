from collections.abc import Sequence
from datetime import UTC, date, datetime, time
from typing import Annotated, Any

from fastapi import APIRouter, Form, HTTPException, Path, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BeforeValidator, Field
from sqlalchemy import Row, delete, false, func, select
from sqlalchemy.orm import selectinload

from app.auth import CurrentUser, cookie_username
from app.db import SessionDep
from app.models import DETAILS_MAX, TITLE_MAX, Source, Tag, Todo
from app.web import safe_next, templates, url_with

router = APIRouter()
TodoId = Annotated[int, Path(ge=1, le=2147483647)]
BulkId = Annotated[int, Field(ge=1, le=2147483647)]
SAME_IMAGE_LIMIT = 20


def blank_date(value: object) -> object:
    return None if value == "" else value


FilterDate = Annotated[date | None, BeforeValidator(blank_date)]


def clean_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise HTTPException(400, "Пустая задача")
    if len(title) > TITLE_MAX:
        raise HTTPException(422, "Заголовок длиннее 500 символов")
    return title


def set_completed(todo: Todo, completed: bool) -> None:
    if todo.completed != completed:
        todo.completed = completed
        todo.closed_at = max(datetime.now(UTC), todo.created_at) if completed else None


async def find_todo(session: SessionDep, todo_id: int, *, lock: bool = False) -> Todo:
    todo = await session.get(Todo, todo_id, with_for_update=lock)
    if todo is None:
        raise HTTPException(404, "Задача не найдена")
    return todo


async def same_image_todos(session: SessionDep, todo: Todo) -> tuple[Sequence[Row[Any]], int]:
    """Другие задачи с такой же картинкой (id, title) и их общее число; для страницы задачи."""
    if not todo.image:
        return [], 0
    query = (
        select(Todo.id, Todo.title, func.count().over().label("total"))
        .where(Todo.image == todo.image, Todo.id != todo.id)
        .order_by(Todo.id)
        .limit(SAME_IMAGE_LIMIT)
    )
    rows = (await session.execute(query)).all()
    return rows, rows[0].total if rows else 0


@router.get("/list")
async def list_todos(
    request: Request,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    tag: Annotated[list[Tag] | None, Query()] = None,
    date_from: Annotated[FilterDate, Query()] = None,
    date_to: Annotated[FilterDate, Query()] = None,
) -> Response:
    selected_tags = tag or []
    conditions = []
    date_error = date_from is not None and date_to is not None and date_from > date_to
    if date_error:
        conditions.append(false())
    if selected_tags:
        conditions.append(Todo.tag.in_(selected_tags))
    if date_from is not None:
        conditions.append(Todo.created_at >= datetime.combine(date_from, time.min, UTC))
    if date_to is not None:
        conditions.append(Todo.created_at <= datetime.combine(date_to, time.max, UTC))

    total = await session.scalar(select(func.count()).select_from(Todo).where(*conditions)) or 0
    pages = max(1, (total + limit - 1) // limit)
    if page > pages and not date_error:
        return RedirectResponse(url_with(request, page=pages), status_code=303)
    rows = await session.scalars(
        select(Todo)
        .options(selectinload(Todo.author))
        .where(*conditions)
        .order_by(Todo.id.desc())
        .offset((min(page, pages) - 1) * limit)
        .limit(limit)
    )
    total_all = (
        await session.scalar(select(func.count()).select_from(Todo)) if conditions else total
    )
    return templates.TemplateResponse(
        request,
        "todos/list.html",
        {
            "todos": rows.all(),
            "tags": Tag,
            "page": page,
            "pages": pages,
            "total": total,
            "total_all": total_all,
            "limit": limit,
            "selected_tags": selected_tags,
            "date_from": date_from,
            "date_to": date_to,
            "date_error": date_error,
        },
    )


@router.get("/todos/{todo_id}")
async def edit_todo(
    request: Request,
    session: SessionDep,
    todo_id: TodoId,
    next_url: Annotated[str | None, Query(alias="next")] = None,
) -> Response:
    todo = await find_todo(session, todo_id)
    # refresh грузит связь всегда, а options у get() не срабатывают для объекта из identity map
    await session.refresh(todo, ["author"])
    same_image, same_image_total = await same_image_todos(session, todo)
    # images импортирует todos, поэтому импорт здесь, а не в начале модуля.
    from app.images import uploaded_images  # noqa: PLC0415 — круговой импорт images ↔ todos

    uploaded = await uploaded_images() if cookie_username(request) else []
    return templates.TemplateResponse(
        request,
        "todos/edit.html",
        {
            "todo": todo,
            "tags": Tag,
            "next_url": safe_next(next_url),
            "same_image": same_image,
            "same_image_total": same_image_total,
            "uploaded": uploaded,
        },
    )


@router.post("/todos", status_code=201)
async def create_todo(
    session: SessionDep,
    user: CurrentUser,
    title: Annotated[str, Form()] = "",
    details: Annotated[str, Form(max_length=DETAILS_MAX)] = "",
    tag: Annotated[Tag, Form()] = Tag.PLANS,
) -> Response:
    todo = Todo(
        title=clean_title(title),
        details=details,
        tag=tag,
        source=Source.CREATED,
        created_at=datetime.now(UTC),
        author_id=user.id,
    )
    session.add(todo)
    await session.commit()
    return Response(status_code=201, headers={"Location": f"/todos/{todo.id}"})


@router.put("/todos/{todo_id}", status_code=204)
async def update_todo(
    session: SessionDep,
    _user: CurrentUser,
    todo_id: TodoId,
    completed: Annotated[bool, Form()] = False,
    title: Annotated[str, Form()] = "",
    details: Annotated[str, Form(max_length=DETAILS_MAX)] = "",
    tag: Annotated[Tag, Form()] = Tag.PLANS,
) -> None:
    todo = await find_todo(session, todo_id, lock=True)
    todo.title = clean_title(title)
    todo.details = details
    todo.tag = tag
    set_completed(todo, completed)
    await session.commit()


@router.patch("/todos/{todo_id}", status_code=204)
async def update_status(
    session: SessionDep, _user: CurrentUser, todo_id: TodoId, completed: Annotated[bool, Form()]
) -> None:
    todo = await find_todo(session, todo_id, lock=True)
    set_completed(todo, completed)
    await session.commit()


# shortcut: картинки общие для нескольких задач, удаление файлов ждёт отдельной сборки мусора
@router.delete("/todos/{todo_id}", status_code=204)
async def delete_todo(session: SessionDep, _user: CurrentUser, todo_id: TodoId) -> None:
    removed = await session.scalar(delete(Todo).where(Todo.id == todo_id).returning(Todo.id))
    if removed is None:
        raise HTTPException(404, "Задача не найдена")
    await session.commit()


@router.delete("/todos")
async def delete_todos(
    session: SessionDep,
    _user: CurrentUser,
    ids: Annotated[list[BulkId] | None, Query(min_length=1)] = None,
    id_from: Annotated[int | None, Query(ge=1, le=2147483647)] = None,
    id_to: Annotated[int | None, Query(ge=1, le=2147483647)] = None,
    all_tasks: Annotated[bool | None, Query(alias="all")] = None,
) -> dict[str, int]:
    range_present = id_from is not None or id_to is not None
    if sum((ids is not None, range_present, all_tasks is not None)) != 1:
        raise HTTPException(422, "Выберите один способ удаления задач")

    statement = delete(Todo)
    if ids is not None:
        statement = statement.where(Todo.id.in_(ids))
    elif range_present:
        if id_from is None or id_to is None or id_from > id_to:
            raise HTTPException(422, "Укажите корректный диапазон ID")
        statement = statement.where(Todo.id.between(id_from, id_to))
    elif not all_tasks:
        raise HTTPException(422, "Для удаления всех задач укажите all=true")

    removed = statement.returning(Todo.id).cte("removed")
    count = await session.scalar(select(func.count()).select_from(removed))
    await session.commit()
    return {"deleted": count or 0}
