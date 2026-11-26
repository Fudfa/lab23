"""Сценарий E7 (A2): вход, выход и уход на вход, когда действие требует входа."""

from uuid import uuid4

import pytest

pytestmark = pytest.mark.e2e


def log_in(page):
    page.get_by_label("Имя пользователя").fill("user")
    page.get_by_label("Пароль").fill("user")
    page.get_by_role("button", name="Войти").click()


def test_login_logout_and_login_after_session_ends(page, base_url):
    # playwright есть только в e2e-образе, а модуль собирают и обычные прогоны pytest
    from playwright.sync_api import expect

    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    page.goto(f"{base_url}/list")
    page.get_by_role("link", name="Войти").click()
    log_in(page)
    expect(page).to_have_url(f"{base_url}/list")
    expect(page.get_by_role("button", name="Выйти")).to_be_visible()

    # Сессия кончилась при открытой странице: действие уводит на вход, после входа — обратно.
    page.context.clear_cookies()
    title = f"E7 {uuid4().hex[:8]}"
    page.get_by_label("Заголовок").fill(title)
    page.get_by_role("button", name="Добавить задачу").click()
    expect(page).to_have_url(f"{base_url}/login?next=%2Flist")
    log_in(page)
    expect(page).to_have_url(f"{base_url}/list")
    expect(page.get_by_text(title)).to_have_count(0)

    page.get_by_role("button", name="Выйти").click()
    expect(page).to_have_url(f"{base_url}/")
    expect(page.get_by_role("link", name="Войти")).to_be_visible()
    assert not errors, errors
