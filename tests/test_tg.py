"""Telegram (SPEC §9 D4, спека 028): бот, панель вкладок и /tg. Сам Telegram не вызывается."""

import re
from datetime import UTC, datetime

import pytest
from aiogram import Bot
from aiogram.types import Chat, InlineKeyboardMarkup, MenuButtonWebApp, Message, Update, User

from app import bot
from app.web import NAV

ORIGIN = "https://todo.example.ngrok-free.app"
URL = f"{ORIGIN}/list"
SECTIONS = [
    [("📋 Задачи", f"{ORIGIN}/list"), ("➕ Новая задача", f"{ORIGIN}/list#title")],
    [("📊 Сводка", f"{ORIGIN}/visualize"), ("👤 Профиль", f"{ORIGIN}/tg")],
]
TABS = ["/list", "/visualize", "/excel", "/tg"]


def buttons(markup: InlineKeyboardMarkup) -> list[list[tuple[str, str]]]:
    return [[(button.text, button.web_app.url) for button in row] for row in markup.inline_keyboard]


# ---------- чат бота ----------


@pytest.mark.parametrize("url", [URL, ORIGIN, f"{ORIGIN}/", f"{ORIGIN}/tg?x=1"])
def test_sections_keyboard_opens_sections_from_origin(url):
    assert buttons(bot.sections_keyboard(url)) == SECTIONS


def test_start_text_greets_by_escaped_name():
    text = bot.start_text("<b>Артем</b> & Co")

    assert text.startswith("👋 Привет, &lt;b&gt;Артем&lt;/b&gt; &amp; Co!\n")
    assert "<b>ToDo</b>" in text
    assert text.count("\n• ") == 3


@pytest.mark.parametrize("name", [None, ""])
def test_start_text_without_name(name):
    assert bot.start_text(name).startswith("👋 Привет!\n")


def test_help_lists_every_command():
    text = bot.help_text()

    for command, description in bot.COMMANDS:
        assert f"/{command} — {description}" in text
    assert "«Войти»" in text


def test_bot_commands_and_descriptions():
    assert [(c.command, c.description) for c in bot.bot_commands()] == [
        ("start", "Начать и показать разделы"),
        ("list", "Открыть список задач"),
        ("new", "Добавить задачу"),
        ("help", "Что умеет бот"),
    ]
    # Лимиты Telegram: описание до 512 символов, короткое — до 120.
    assert 0 < len(bot.DESCRIPTION) <= 512
    assert 0 < len(bot.SHORT_DESCRIPTION) <= 120


def test_menu_button_opens_webapp_url():
    button = bot.menu_button(URL)

    assert isinstance(button, MenuButtonWebApp)
    assert button.text == "ToDo"
    assert button.web_app.url == URL


@pytest.fixture
def answers(monkeypatch) -> list[tuple[str, InlineKeyboardMarkup | None]]:
    """Ответы бота вместо запросов к Telegram."""
    sent: list[tuple[str, InlineKeyboardMarkup | None]] = []

    async def answer(self, text, reply_markup=None, **kwargs):
        sent.append((text, reply_markup))

    monkeypatch.setattr(Message, "answer", answer)
    return sent


async def send(text: str, first_name: str = "Артем") -> None:
    """Прогнать сообщение через диспетчер с настоящими фильтрами команд."""
    message = Message(
        message_id=1,
        date=datetime.now(UTC),
        chat=Chat(id=1, type="private"),
        from_user=User(id=1, is_bot=False, first_name=first_name),
        text=text,
    )
    await bot.build_dispatcher(URL).feed_update(
        Bot("123:abc"), Update(update_id=1, message=message)
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("text", "reply", "keyboard"),
    [
        ("/start", bot.start_text("Артем"), SECTIONS),
        ("/list", bot.LIST_TEXT, [[("Открыть задачи", f"{ORIGIN}/list")]]),
        ("/new", bot.NEW_TEXT, [[("Добавить задачу", f"{ORIGIN}/list#title")]]),
        ("/help", bot.help_text(), SECTIONS),
        ("привет", bot.UNKNOWN_TEXT, SECTIONS),
        ("/unknown", bot.UNKNOWN_TEXT, SECTIONS),
    ],
)
async def test_messages_get_their_answer_and_keyboard(answers, text, reply, keyboard):
    await send(text)

    [(answer_text, markup)] = answers
    assert answer_text == reply
    assert buttons(markup) == keyboard


@pytest.mark.anyio
async def test_setup_profile_sets_commands_descriptions_and_menu():
    calls: dict[str, object] = {}

    class FakeBot:
        async def set_my_commands(self, commands):
            calls["commands"] = [c.command for c in commands]

        async def set_my_short_description(self, short_description):
            calls["short"] = short_description

        async def set_my_description(self, description):
            calls["description"] = description

        async def set_chat_menu_button(self, menu_button):
            calls["menu"] = menu_button.web_app.url

    await bot.setup_profile(FakeBot(), URL)

    assert calls == {
        "commands": ["start", "list", "new", "help"],
        "short": bot.SHORT_DESCRIPTION,
        "description": bot.DESCRIPTION,
        "menu": URL,
    }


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


# ---------- mini app ----------


def tabbar(html: str) -> str:
    [block] = re.findall(r'<nav class="tabbar".*?</nav>', html, flags=re.DOTALL)
    return block


@pytest.mark.anyio
async def test_tabbar_has_tabs_and_more_with_rest_of_nav(client):
    response = await client.get("/list", headers={"Accept": "text/html"})

    assert response.status_code == 200
    block = tabbar(response.text)
    assert 'aria-label="Разделы mini app"' in block
    hrefs = re.findall(r'href="([^"]+)"', block)
    assert hrefs[:4] == TABS
    assert sorted(hrefs) == sorted(path for path, _ in NAV)
    assert '<a class="tabbar__tab" href="/list" aria-current="page">' in block
    assert block.count('aria-current="page"') == 1
    assert ">Ещё<" in block


@pytest.mark.anyio
async def test_tabbar_marks_more_when_page_is_inside_it(client):
    response = await client.get("/generator", headers={"Accept": "text/html"})

    block = tabbar(response.text)
    assert "tabbar__tab--active" in block
    assert '<a href="/generator" aria-current="page">' in block


@pytest.mark.anyio
async def test_tg_page_has_profile_card_and_outside_hint(client):
    response = await client.get("/tg", headers={"Accept": "text/html"})

    assert response.status_code == 200
    assert 'id="tg-user"' in response.text
    for field in (
        "tg-id",
        "tg-first-name",
        "tg-last-name",
        "tg-username",
        "tg-language",
        "tg-platform",
        "tg-premium",
        "tg-name",
        "tg-handle",
        "tg-initials",
        "tg-photo",
    ):
        assert f'id="{field}"' in response.text
    assert "Откройте эту страницу из бота" in response.text
    assert "/static/js/tg.js" in response.text
    assert "telegram-web-app.js" in response.text


@pytest.mark.anyio
async def test_tg_script_is_served(client):
    response = await client.get("/static/js/tg.js")

    assert response.status_code == 200
    assert "initDataUnsafe" in response.text
    assert "innerHTML" not in response.text


def test_telegram_is_in_nav():
    assert ("/tg", "Telegram") in NAV


@pytest.mark.anyio
@pytest.mark.parametrize("path", ["/", "/list", "/tg"])
async def test_static_links_have_no_scheme_for_https_proxy(client, path):
    """Через ngrok страница по https, а приложение видит http: абсолютный http:// блокируется."""
    response = await client.get(path, headers={"Accept": "text/html"})

    assert 'href="/static/css/tokens.css"' in response.text
    assert 'href="/static/css/app.css"' in response.text
    assert 'src="/static/js/app.js"' in response.text
    assert "://test/static/" not in response.text
