"""Telegram-бот (SPEC §9 D4, спека 028): разделы WebApp, команды, описание; long polling."""

import asyncio
import html
import sys
from urllib.parse import urljoin

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)
from loguru import logger

from app.config import settings

# Разделы mini app: две строки по две кнопки, путь — от origin WEBAPP_URL.
SECTIONS = (
    (("📋 Задачи", "/list"), ("➕ Новая задача", "/list#title")),
    (("📊 Сводка", "/visualize"), ("👤 Профиль", "/tg")),
)
COMMANDS = (
    ("start", "Начать и показать разделы"),
    ("list", "Открыть список задач"),
    ("new", "Добавить задачу"),
    ("help", "Что умеет бот"),
)

SHORT_DESCRIPTION = "Задачи команды прямо в Telegram: список, фильтры, отметки и сводка по тегам."
DESCRIPTION = (
    "ToDo — общий список задач команды.\n\n"
    "📋 Список с фильтрами по тегам и датам\n"
    "✅ Отметка «выполнено» в одно касание\n"
    "📊 Сводка задач по тегам\n"
    "📥 Экспорт и импорт Excel\n\n"
    "Нажмите «Начать», чтобы открыть разделы."
)
LIST_TEXT = "📋 <b>Список задач</b>\nФильтры, страницы и отметки — внутри."
NEW_TEXT = "➕ <b>Новая задача</b>\nФорма откроется с курсором в поле «Заголовок»."
UNKNOWN_TEXT = "Я понимаю команды /start, /list, /new и /help. Разделы — кнопками ниже."


def section_url(url: str, path: str) -> str:
    """Адрес раздела: origin из WEBAPP_URL и путь раздела."""
    return urljoin(url, path)


def webapp_button(url: str, text: str, path: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, web_app=WebAppInfo(url=section_url(url, path)))


def sections_keyboard(url: str) -> InlineKeyboardMarkup:
    rows = [[webapp_button(url, text, path) for text, path in row] for row in SECTIONS]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def single_keyboard(url: str, text: str, path: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[webapp_button(url, text, path)]])


def start_text(first_name: str | None) -> str:
    greeting = f"👋 Привет, {html.escape(first_name)}!" if first_name else "👋 Привет!"
    return (
        f"{greeting}\n\n"
        "<b>ToDo</b> — задачи команды прямо в Telegram.\n"
        "• список и фильтры по тегам и датам\n"
        "• отметка «выполнено» в одно касание\n"
        "• сводка задач по тегам\n\n"
        "Нажмите раздел ниже или кнопку «ToDo» рядом с полем ввода."
    )


def help_text() -> str:
    commands = "\n".join(f"/{command} — {description}" for command, description in COMMANDS)
    return (
        "<b>Что умеет бот</b>\n\n"
        "Бот открывает ToDo как mini app — сайт прямо в Telegram.\n\n"
        f"{commands}\n\n"
        "Смотреть задачи можно без входа. Чтобы добавлять и менять их, "
        "нажмите «Войти» в mini app."
    )


def bot_commands() -> list[BotCommand]:
    return [BotCommand(command=command, description=text) for command, text in COMMANDS]


def menu_button(url: str) -> MenuButtonWebApp:
    return MenuButtonWebApp(text="ToDo", web_app=WebAppInfo(url=url))


async def setup_profile(bot: Bot, url: str) -> None:
    """Меню команд, описания и кнопка меню — то, что пользователь видит до первого сообщения."""
    await bot.set_my_commands(bot_commands())
    await bot.set_my_short_description(short_description=SHORT_DESCRIPTION)
    await bot.set_my_description(description=DESCRIPTION)
    await bot.set_chat_menu_button(menu_button=menu_button(url))


def check_settings(token: str, url: str) -> list[str]:
    """Имена переменных, которых не хватает для запуска бота."""
    missing = []
    if not token:
        missing.append("BOT_TOKEN")
    if not url.startswith("https://"):
        missing.append("WEBAPP_URL (нужен https://)")
    return missing


def build_dispatcher(url: str) -> Dispatcher:
    dispatcher = Dispatcher()

    @dispatcher.message(CommandStart())
    async def start(message: Message) -> None:
        name = message.from_user.first_name if message.from_user else None
        await message.answer(start_text(name), reply_markup=sections_keyboard(url))

    @dispatcher.message(Command("list"))
    async def list_command(message: Message) -> None:
        await message.answer(
            LIST_TEXT, reply_markup=single_keyboard(url, "Открыть задачи", "/list")
        )

    @dispatcher.message(Command("new"))
    async def new_command(message: Message) -> None:
        markup = single_keyboard(url, "Добавить задачу", "/list#title")
        await message.answer(NEW_TEXT, reply_markup=markup)

    @dispatcher.message(Command("help"))
    async def help_command(message: Message) -> None:
        await message.answer(help_text(), reply_markup=sections_keyboard(url))

    # Последним: сюда попадает всё, что не поймали команды выше.
    @dispatcher.message()
    async def unknown(message: Message) -> None:
        await message.answer(UNKNOWN_TEXT, reply_markup=sections_keyboard(url))

    return dispatcher


async def run() -> None:
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    await setup_profile(bot, settings.webapp_url)
    logger.info("Бот запущен, mini app: {}", settings.webapp_url)
    await build_dispatcher(settings.webapp_url).start_polling(bot)


def main() -> int:
    missing = check_settings(settings.bot_token, settings.webapp_url)
    if missing:
        # Токен в лог не пишется: только имена переменных.
        logger.error("Бот не запущен, заполните в .env: {}", ", ".join(missing))
        return 1
    asyncio.run(run())
    return 0


if __name__ == "__main__":
    sys.exit(main())
