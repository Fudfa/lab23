from datetime import UTC, datetime, timedelta, timezone
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.excel import EXCEL_COLUMNS, XLSX_MEDIA_TYPE
from app.models import Source, Tag, Todo

pytest_plugins = ["tests.stand_a"]
pytestmark = pytest.mark.anyio


def workbook_rows(content: bytes) -> list[tuple[object, ...]]:
    workbook = load_workbook(BytesIO(content), data_only=True)
    return list(workbook.active.iter_rows(values_only=True))


def naive_datetime(*args):
    return datetime(*args, tzinfo=UTC).replace(tzinfo=None)


async def test_export_empty_database(client):
    response = await client.get("/excel/export.xlsx")

    assert response.status_code == 200
    assert response.headers["content-type"] == XLSX_MEDIA_TYPE
    assert response.headers["content-disposition"].startswith('attachment; filename="todos-')
    assert workbook_rows(response.content) == [EXCEL_COLUMNS]


async def test_export_all_values_in_id_order(client, db_session):
    first = Todo(
        title="Первая",
        details="Описание",
        completed=True,
        tag=Tag.STUDY,
        source=Source.CREATED,
        created_at=datetime(2026, 11, 26, 9, tzinfo=UTC),
        closed_at=datetime(2026, 11, 26, 10, tzinfo=UTC),
    )
    second = Todo(
        title="Вторая",
        details="",
        completed=False,
        tag=Tag.PERSONAL,
        source=Source.GENERATED,
        created_at=datetime(2026, 11, 27, 9, tzinfo=UTC),
    )
    db_session.add_all([first, second])
    await db_session.commit()

    response = await client.get("/excel/export.xlsx")
    header, row1, row2 = workbook_rows(response.content)

    assert header == EXCEL_COLUMNS
    assert row1 == (
        first.id,
        "Первая",
        "Описание",
        True,
        "учёба",
        naive_datetime(2026, 11, 26, 9),
        naive_datetime(2026, 11, 26, 10),
    )
    assert row2 == (
        second.id,
        "Вторая",
        None,
        False,
        "личное",
        naive_datetime(2026, 11, 27, 9),
        None,
    )


async def test_export_converts_datetime_to_utc(client, db_session):
    plus_three = timezone(timedelta(hours=3))
    db_session.add(
        Todo(
            title="Часовой пояс",
            completed=False,
            tag=Tag.PLANS,
            created_at=datetime(2026, 11, 26, 13, tzinfo=plus_three),
        )
    )
    await db_session.commit()

    response = await client.get("/excel/export.xlsx")

    assert workbook_rows(response.content)[1][5] == naive_datetime(2026, 11, 26, 10)


async def test_excel_page_has_export_import_and_footer(client):
    response = await client.get("/excel")

    assert response.status_code == 200
    assert 'href="/excel/export.xlsx"' in response.text
    assert 'action="/excel/import"' in response.text
    assert 'accept=".xlsx"' in response.text
    assert '<label for="excel-file">' in response.text
    assert "Экспорт и импорт" in response.text
