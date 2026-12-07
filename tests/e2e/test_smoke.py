"""Сценарий E1 (smoke, SPEC §9 D1): стенд отвечает, вход под user/user, создание и удаление задачи."""

import json
from uuid import uuid4

import pytest

pytestmark = pytest.mark.e2e


def test_smoke_stand_answers_in_browser(page, base_url):
    response = page.goto(f"{base_url}/healthz")
    assert response is not None
    assert response.status == 200
    assert json.loads(response.text()) == {"status": "ok"}


def test_smoke_login_create_and_delete(page, base_url):
    from playwright.sync_api import expect

    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "console", lambda message: errors.append(message.text) if message.type == "error" else None
    )
    page.on("dialog", lambda dialog: dialog.accept())

    assert page.goto(base_url).ok
    assert page.goto(f"{base_url}/list").ok

    page.get_by_role("link", name="Войти").click()
    page.get_by_label("Имя пользователя").fill("user")
    page.get_by_label("Пароль").fill("user")
    page.get_by_role("button", name="Войти").click()
    expect(page.get_by_role("button", name="Выйти")).to_be_visible()
    page.goto(f"{base_url}/list")

    title = f"E1 {uuid4().hex[:10]}"
    page.get_by_label("Заголовок").fill(title)
    page.get_by_role("button", name="Добавить задачу").click()
    row = page.get_by_role("listitem").filter(has_text=title)
    expect(row).to_have_count(1)

    row.get_by_role("button", name="Удалить").click()
    expect(row).to_have_count(0)
    assert not errors, errors
