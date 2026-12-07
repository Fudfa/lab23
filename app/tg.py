"""Страница /tg: данные пользователя Telegram внутри mini app (SPEC §9 D4)."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.web import templates

router = APIRouter()


@router.get("/tg", response_class=HTMLResponse)
async def tg_page(request: Request) -> HTMLResponse:
    # shortcut: initData не проверяется, потому что сервер не использует данные пользователя;
    # если начнёт использовать — проверять подпись HMAC-SHA256 с ключом из BOT_TOKEN.
    return templates.TemplateResponse(request, "tg/index.html")
