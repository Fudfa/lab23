from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.excel import EXCEL_COLUMNS, MAX_XLSX_SIZE
from app.models import ImportLog, Source, Tag, Todo
from tests.helpers import make_xlsx as build_xlsx

pytestmark = pytest.mark.anyio


def naive_datetime(*args):
    return datetime(*args, tzinfo=UTC).replace(tzinfo=None)


def make_xlsx(rows, columns=EXCEL_COLUMNS):
    values = [[row.get(column) for column in columns] for row in rows]
    helper_columns = None if tuple(columns) == EXCEL_COLUMNS else columns
    return build_xlsx(values, helper_columns)


def valid_row(**changes):
    row = {
        "id": 77,
        "title": "Из Excel",
        "details": "Описание",
        "completed": False,
        "tag": "учёба",
        "created_at": naive_datetime(2026, 11, 25, 10),
        "closed_at": None,
    }
    row.update(changes)
    return row


async def todo_count(db_session):
    return await db_session.scalar(select(func.count()).select_from(Todo))


async def post_xlsx(auth_client, content, filename="tasks.xlsx"):
    return await auth_client.post(
        "/excel/import",
        files={"file": (filename, content, "application/octet-stream")},
        headers={"Accept": "text/html"},
    )


async def test_import_creates_todos_log_and_file(
    auth_client, db_session, user, tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    content = make_xlsx(
        [
            valid_row(),
            valid_row(
                id=1,
                title="Готово",
                completed="ДА",
                tag="ЛИЧНОЕ",
                created_at=naive_datetime(2026, 11, 20, 10),
                closed_at=naive_datetime(2026, 11, 21, 11),
            ),
        ]
    )

    response = await post_xlsx(auth_client, content)
    todos = list((await db_session.scalars(select(Todo).order_by(Todo.id))).all())
    log = await db_session.scalar(select(ImportLog))

    assert response.status_code == 200
    assert "Импортировано 2 задач" in response.text
    assert [todo.title for todo in todos] == ["Из Excel", "Готово"]
    assert all(todo.source == Source.EXPORTED for todo in todos)
    assert all(todo.author_id == user.id for todo in todos)
    assert todos[0].tag == Tag.STUDY
    assert todos[0].created_at.tzinfo is not None
    assert todos[1].completed is True
    assert todos[1].tag == Tag.PERSONAL
    assert log is not None
    assert log.rows == 2
    assert (tmp_path / "imports" / log.stored_name).read_bytes() == content
    task_list = await auth_client.get("/list")
    assert "Из Excel" in task_list.text
    assert "автор tester" in task_list.text
    assert ">exported<" in task_list.text


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (True, True),
        (False, False),
        (1, True),
        (0, False),
        ("true", True),
        ("FALSE", False),
        ("да", True),
        ("НЕТ", False),
    ],
)
async def test_import_boolean_variants(
    auth_client, db_session, tmp_path, monkeypatch, value, expected
):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    changes = {"completed": value}
    if expected:
        changes["closed_at"] = naive_datetime(2026, 11, 26, 10)
    response = await post_xlsx(auth_client, make_xlsx([valid_row(**changes)]))

    todo = await db_session.scalar(select(Todo))
    assert response.status_code == 200
    assert todo is not None
    assert todo.completed is expected


@pytest.mark.parametrize(
    ("changes", "column"),
    [
        ({"title": "   "}, "title"),
        ({"title": "x" * 501}, "title"),
        ({"details": "x" * 5001}, "details"),
        ({"completed": "maybe"}, "completed"),
        ({"tag": "работа"}, "tag"),
        ({"completed": False, "closed_at": naive_datetime(2026, 11, 26)}, "closed_at"),
        ({"completed": True, "closed_at": None}, "closed_at"),
        (
            {
                "completed": True,
                "created_at": naive_datetime(2026, 11, 26),
                "closed_at": naive_datetime(2026, 11, 25),
            },
            "closed_at",
        ),
        ({"created_at": "не дата"}, "created_at"),
    ],
)
async def test_import_rejects_invalid_row_atomically(
    auth_client, db_session, tmp_path, monkeypatch, changes, column
):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db_session.add(Todo(title="Существующая"))
    await db_session.commit()

    response = await post_xlsx(
        auth_client, make_xlsx([valid_row(title="Валидная"), valid_row(**changes)])
    )

    assert response.status_code == 422
    assert f"{column} —" in response.text
    assert await todo_count(db_session) == 1
    assert not (tmp_path / "imports").exists()


@pytest.mark.parametrize(
    ("filename", "content", "message"),
    [
        ("tasks.csv", b"a,b", "расширением .xlsx"),
        ("tasks.xlsx", b"not a workbook", "не удалось открыть"),
        ("tasks.xlsx", make_xlsx([]), "нет строк данных"),
        (
            "tasks.xlsx",
            make_xlsx([valid_row()], columns=EXCEL_COLUMNS[:-1]),
            "ожидаются колонки",
        ),
        (
            "tasks.xlsx",
            make_xlsx([valid_row()], columns=(*EXCEL_COLUMNS, "extra")),
            "лишние",
        ),
    ],
)
async def test_import_rejects_bad_file(
    auth_client, db_session, tmp_path, monkeypatch, filename, content, message
):
    monkeypatch.setattr(settings, "data_dir", tmp_path)

    response = await post_xlsx(auth_client, content, filename)

    assert response.status_code == 422
    assert message in response.text
    assert await todo_count(db_session) == 0


async def test_import_rejects_oversized_file(auth_client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)

    response = await post_xlsx(auth_client, b"x" * (MAX_XLSX_SIZE + 1))

    assert response.status_code == 413
    assert "Файл больше 5 МБ" in response.text


async def test_import_requires_file_and_login(client, auth_client):
    missing = await auth_client.post("/excel/import", headers={"Accept": "text/html"})
    anonymous = await client.post(
        "/excel/import",
        files={"file": ("tasks.xlsx", make_xlsx([valid_row()]))},
    )

    assert missing.status_code == 422
    assert "выберите файл" in missing.text
    assert anonymous.status_code == 401


async def test_import_ignores_existing_id(auth_client, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    existing = Todo(title="Не менять")
    db_session.add(existing)
    await db_session.commit()

    response = await post_xlsx(auth_client, make_xlsx([valid_row(id=existing.id, title="Новая")]))
    todos = list((await db_session.scalars(select(Todo).order_by(Todo.id))).all())

    assert response.status_code == 200
    assert [(todo.id, todo.title) for todo in todos] == [
        (existing.id, "Не менять"),
        (existing.id + 1, "Новая"),
    ]


async def test_import_removes_file_when_commit_fails(
    auth_client, db_session, tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "data_dir", tmp_path)

    async def fail_commit():
        raise RuntimeError("commit failed")

    monkeypatch.setattr(db_session, "commit", fail_commit)
    with pytest.raises(RuntimeError, match="commit failed"):
        await post_xlsx(auth_client, make_xlsx([valid_row()]))

    imports = tmp_path / "imports"
    assert imports.is_dir()
    assert list(imports.iterdir()) == []
