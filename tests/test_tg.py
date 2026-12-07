"""Telegram (SPEC §9 D4): страница /tg и чистые функции бота. Сам Telegram не вызывается."""

import pytest
from aiogram.types import InlineKeyboardMarkup, MenuButtonWebApp

from app import bot
from app.web import NAV

URL = "https://todo.example.ngrok-free.app/list"


@pytest.mark.anyio
async def test_tg_page_has_user_block_and_outside_hint(client):
    response = await client.get("/tg", headers={"Accept": "text/html"})

    assert response.status_code == 200
    assert 'id="tg-user"' in response.text
    for field in ("tg-id", "tg-first-name", "tg-last-name", "tg-username", "tg-language"):
        assert f'id="{field}"' in response.text
    assert "Откройте эту страницу из бота" in response.text
    assert "/static/js/tg.js" in response.text
    assert "telegram-web-app.js" in response.text


@pytest.mark.anyio
async def test_tg_script_is_served(client):
    response = await client.get("/static/js/tg.js")

    assert response.status_code == 200
    assert "initDataUnsafe" in response.text


def test_telegram_is_in_nav():
    assert ("/tg", "Telegram") in NAV


def test_keyboard_opens_webapp_url():
    keyboard = bot.webapp_keyboard(URL)

    assert isinstance(keyboard, InlineKeyboardMarkup)
    [[button]] = keyboard.inline_keyboard
    assert button.text == "Открыть ToDo"
    assert button.web_app.url == URL


def test_menu_button_opens_webapp_url():
    button = bot.menu_button(URL)

    assert isinstance(button, MenuButtonWebApp)
    assert button.web_app.url == URL


@pytest.mark.parametrize(
    ("token", "url", "missing"),
    [
        ("123:abc", URL, []),
        ("", URL, ["BOT_TOKEN"]),
        ("123:abc", "http://insecure.example/list", ["WEBAPP_URL (нужен https://)"]),
        ("", "", ["BOT_TOKEN", "WEBAPP_URL (нужен https://)"]),
    ],
)
def test_check_settings_names_missing_variables(token, url, missing):
    assert bot.check_settings(token, url) == missing


def test_main_without_token_exits_without_network(monkeypatch):
    monkeypatch.setattr(bot.settings, "bot_token", "")
    monkeypatch.setattr(bot.settings, "webapp_url", URL)

    def fail() -> None:
        raise AssertionError("бот не должен подключаться к Telegram без токена")

    monkeypatch.setattr(bot, "run", fail)

    assert bot.main() == 1


@pytest.mark.anyio
async def test_start_handler_answers_with_webapp_button():
    dispatcher = bot.build_dispatcher(URL)
    [handler] = dispatcher.message.handlers
    answers = []

    class FakeMessage:
        async def answer(self, text, reply_markup=None):
            answers.append((text, reply_markup))

    await handler.callback(FakeMessage())

    [(text, markup)] = answers
    assert text == bot.START_TEXT
    assert markup.inline_keyboard[0][0].web_app.url == URL
