"""Telegram-бот (SPEC §9 D4): long polling, кнопка WebApp в меню и в ответе на /start."""

import asyncio
import sys

from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)
from loguru import logger

from app.config import settings

BUTTON_TEXT = "Открыть ToDo"
START_TEXT = "Список задач открывается прямо в Telegram — нажмите кнопку ниже."


def webapp_keyboard(url: str) -> InlineKeyboardMarkup:
    """Клавиатура с одной кнопкой, которая открывает mini app."""
    button = InlineKeyboardButton(text=BUTTON_TEXT, web_app=WebAppInfo(url=url))
    return InlineKeyboardMarkup(inline_keyboard=[[button]])


def menu_button(url: str) -> MenuButtonWebApp:
    return MenuButtonWebApp(text="ToDo", web_app=WebAppInfo(url=url))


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
        await message.answer(START_TEXT, reply_markup=webapp_keyboard(url))

    return dispatcher


async def run() -> None:
    bot = Bot(settings.bot_token)
    await bot.set_chat_menu_button(menu_button=menu_button(settings.webapp_url))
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
