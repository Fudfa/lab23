"""Сценарий E4 (B3): экспорт и обратный импорт Excel через интерфейс."""

from uuid import uuid4

import pytest

pytestmark = pytest.mark.e2e


def keep_only(path, title: str) -> None:
    """Экспорт выгружает всю БД: для импорта оставляем строку сценария, чужие задачи не трогаем."""
    from openpyxl import load_workbook

    book = load_workbook(path)
    sheet = book.active
    for row in range(sheet.max_row, 1, -1):
        if sheet.cell(row, 2).value != title:
            sheet.delete_rows(row)
    assert sheet.max_row == 2, "в выгрузке нет задачи сценария"
    book.save(path)


def test_export_and_import_excel(page, base_url, tmp_path):
    from playwright.sync_api import expect

    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "console", lambda message: errors.append(message.text) if message.type == "error" else None
    )
    page.on("dialog", lambda dialog: dialog.accept())

    page.goto(f"{base_url}/login?next=/excel")
    page.get_by_label("Имя пользователя").fill("user")
    page.get_by_label("Пароль").fill("user")
    page.get_by_role("button", name="Войти").click()
    expect(page).to_have_url(f"{base_url}/excel")
    suffix = uuid4().hex[:10]
    title = f"E4 {suffix}"
    created = page.request.post(
        f"{base_url}/todos",
        form={"title": title, "details": "Цикл Excel", "tag": "учёба"},
    )
    assert created.status == 201

    with page.expect_download() as download_info:
        page.get_by_role("link", name="Скачать Excel").click()
    workbook = tmp_path / f"e4-{suffix}.xlsx"
    download_info.value.save_as(workbook)
    keep_only(workbook, title)

    page.get_by_label("Файл Excel").set_input_files(workbook)
    page.get_by_role("button", name="Импортировать").click()
    expect(page.get_by_text("Импортировано 1 задач.")).to_be_visible()
    page.get_by_role("link", name="Открыть журнал").click()
    expect(page.get_by_role("cell", name=workbook.name)).to_be_visible()

    page.goto(f"{base_url}/list")
    rows = page.get_by_role("listitem").filter(has_text=title)
    expect(rows).to_have_count(2)
    for index in range(2):
        href = rows.nth(index).get_by_role("link", name="Изменить").get_attribute("href")
        assert href is not None
        todo_id = href.split("/todos/", 1)[1].split("?", 1)[0]
        deleted = page.request.delete(f"{base_url}/todos/{todo_id}")
        assert deleted.status == 204

    assert not errors, errors
