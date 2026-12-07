"""Запустить отдельно с Playwright и BASE_URL тестового стенда с пустым списком."""

import os
from pathlib import Path
from tempfile import mkdtemp
from uuid import uuid4

from playwright.sync_api import Page, expect, sync_playwright


def check_list_flow(page: Page, base_url: str, username: str, artifacts: Path, width: int) -> None:
    page.goto(f"{base_url}/list?page=3&limit=5")
    row = page.get_by_role("listitem").filter(has_text=f"{username} Задача 00")
    expect(row).to_be_visible()
    page.screenshot(path=artifacts / f"list-{width}.png", full_page=True)
    row.get_by_role("link", name="Изменить").click()
    page.get_by_label("Заголовок").fill(f"{username} Исправлено")
    page.screenshot(path=artifacts / f"edit-{width}.png", full_page=True)
    page.get_by_role("button", name="Сохранить").click()
    expect(page).to_have_url(f"{base_url}/list?page=3&limit=5")
    updated = page.get_by_role("listitem").filter(has_text=f"{username} Исправлено")
    expect(updated).to_be_visible()

    page.get_by_label("Показывать по").select_option("20")
    expect(page).to_have_url(f"{base_url}/list?page=1&limit=20")
    page.get_by_role("checkbox", name="личное").check()
    page.get_by_role("button", name="Применить", exact=True).click()
    expect(page.get_by_role("listitem").filter(has_text=username)).to_have_count(5)
    expect(page.get_by_text("Найдено: 5")).to_be_visible()
    page.locator(".todo").get_by_role("link", name="Изменить").first.click()
    page.get_by_role("link", name="Все задачи с тегом «личное»").click()
    expect(page.get_by_role("listitem").filter(has_text=username)).to_have_count(5)
    expect(page.get_by_text("Найдено: 5")).to_be_visible()

    page.goto(f"{base_url}/visualize")
    expect(page.locator('img[src="/visualize.png"]')).to_be_visible()
    page.wait_for_function("document.querySelector('img').naturalWidth === 1200")
    page.screenshot(path=artifacts / f"visualize-{width}.png", full_page=True)
    page.goto(base_url)
    expect(page.get_by_role("article")).to_have_count(4)
    page.screenshot(path=artifacts / f"team-{width}.png", full_page=True)


def verify_list(page: Page, base_url: str, artifacts: Path, width: int) -> None:
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "console", lambda message: errors.append(message.text) if message.type == "error" else None
    )
    page.on("dialog", lambda dialog: dialog.accept())
    username = f"browser_{uuid4().hex[:12]}"
    password = f"Browser-{uuid4().hex}"
    page.goto(f"{base_url}/register")
    page.get_by_label("Имя пользователя").fill(username)
    page.locator('input[name="password"]').fill(password)
    page.locator('input[name="password2"]').fill(password)
    page.get_by_role("button", name="Зарегистрироваться").click()
    expect(page).to_have_url(f"{base_url}/list")

    created: list[str] = []
    try:
        smoke_title = f"{username} Быстрая проверка"
        page.get_by_label("Заголовок").fill(smoke_title)
        with page.expect_response(
            lambda response: response.request.method == "POST" and response.url.endswith("/todos")
        ) as posted:
            page.get_by_role("button", name="Добавить задачу").click()
        assert posted.value.status == 201
        created.append(posted.value.headers["location"])
        smoke_row = page.get_by_role("listitem").filter(has_text=smoke_title)
        smoke_row.get_by_role("button", name="Выполнено", exact=True).click()
        expect(smoke_row.get_by_role("button", name="Не выполнено", exact=True)).to_be_visible()
        smoke_row.get_by_role("button", name="Удалить", exact=True).click()
        expect(smoke_row).to_have_count(0)

        for index in range(11):
            title = f"{username} Задача {index:02d}"
            tag = "учёба" if index % 2 == 0 else "личное"
            response = page.request.post(f"{base_url}/todos", form={"title": title, "tag": tag})
            assert response.status == 201
            created.append(response.headers["location"])

        check_list_flow(page, base_url, username, artifacts, width)
        assert not errors, errors
        print(f"{width}px: E2 и E3 пройдены, график и главная открываются, ошибок консоли нет")
    finally:
        for path in created:
            page.request.delete(base_url + path)


def main() -> None:
    base_url = os.environ.get("BASE_URL", "http://localhost:8000").rstrip("/")
    artifacts = Path(os.environ.get("E2E_ARTIFACTS") or mkdtemp(prefix="lab23-e2e-"))
    artifacts.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for width in (1280, 375):
            page = browser.new_page(viewport={"width": width, "height": 900})
            verify_list(page, base_url, artifacts, width)
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
