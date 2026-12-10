"""Вход и регистрация: пароли, JWT в cookie, OptionalUser и CurrentUser (SPEC §9 A2, A3, §8.4)."""

import re
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.db import SessionDep
from app.models import User
from app.web import safe_next, templates

COOKIE = "access_token"
ALGORITHM = "HS256"
LOGIN_ERROR = "Неверное имя или пароль"
USERNAME_RE = re.compile(r"[a-z0-9_]{3,32}")
PASSWORD_MIN = 8

router = APIRouter()
password_hash = PasswordHash.recommended()
bearer = OAuth2PasswordBearer(tokenUrl="/token", auto_error=False)


def create_access_token(username: str) -> str:
    expires = datetime.now(UTC) + timedelta(minutes=settings.access_token_minutes)
    return jwt.encode({"sub": username, "exp": expires}, settings.secret_key, algorithm=ALGORITHM)


def decode_username(token: str | None) -> str | None:
    """Имя из JWT; чужая подпись, просроченный или испорченный токен — None."""
    if not token:
        return None
    try:
        payload = jwt.decode(
            token, settings.secret_key, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]}
        )
    except jwt.InvalidTokenError:
        return None
    return payload["sub"]


def cookie_username(request: Request) -> str | None:
    """Имя вошедшего для шаблонов: только cookie, без запроса к БД."""
    return decode_username(request.cookies.get(COOKIE))


async def get_optional_user(
    request: Request, session: SessionDep, token: Annotated[str | None, Depends(bearer)]
) -> User | None:
    username = decode_username(request.cookies.get(COOKIE) or token)
    if username is None:
        return None
    return await session.scalar(select(User).where(User.username == username))


OptionalUser = Annotated[User | None, Depends(get_optional_user)]


async def get_current_user(user: OptionalUser) -> User:
    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Нужно войти", headers={"WWW-Authenticate": "Bearer"}
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def authenticate(session: AsyncSession, username: str, password: str) -> User | None:
    user = await session.scalar(select(User).where(User.username == username))
    if user is None or not await run_in_threadpool(
        password_hash.verify, password, user.password_hash
    ):
        return None
    return user


def signed_in(url: str, username: str) -> RedirectResponse:
    """303 на url с cookie входа."""
    response = RedirectResponse(url, status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        COOKIE,
        create_access_token(username),
        max_age=settings.access_token_minutes * 60,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
    return response


async def ensure_default_user(session: AsyncSession) -> None:
    """Учётка user:user из ТЗ (3.1.2): создаётся, если её нет; повторный вызов ничего не меняет."""
    hashed = await run_in_threadpool(password_hash.hash, "user")
    await session.execute(
        insert(User)
        .values(username="user", password_hash=hashed)
        .on_conflict_do_nothing(index_elements=[User.username])
    )
    await session.commit()


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, next: Annotated[str, Query()] = "/list") -> HTMLResponse:
    return templates.TemplateResponse(request, "auth/login.html", {"next": safe_next(next)})


@router.post("/login", response_class=HTMLResponse)
async def login(
    request: Request,
    session: SessionDep,
    username: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    next: Annotated[str, Form()] = "/list",
) -> Response:
    user = await authenticate(session, username, password)
    if user is None:
        context = {"next": safe_next(next), "username": username, "error": LOGIN_ERROR}
        return templates.TemplateResponse(
            request, "auth/login.html", context, status_code=status.HTTP_401_UNAUTHORIZED
        )
    return signed_in(safe_next(next), user.username)


@router.post("/logout")
async def logout() -> RedirectResponse:
    response = RedirectResponse("/", status.HTTP_303_SEE_OTHER)
    response.delete_cookie(COOKIE, httponly=True, samesite="lax", secure=settings.cookie_secure)
    return response


@router.post("/token")
async def token(
    session: SessionDep, form: Annotated[OAuth2PasswordRequestForm, Depends()]
) -> dict[str, str]:
    user = await authenticate(session, form.username, form.password)
    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, LOGIN_ERROR, headers={"WWW-Authenticate": "Bearer"}
        )
    return {"access_token": create_access_token(user.username), "token_type": "bearer"}


@router.get("/register", response_class=HTMLResponse)
async def register_page(request: Request, next: Annotated[str, Query()] = "/list") -> HTMLResponse:
    return templates.TemplateResponse(request, "auth/register.html", {"next": safe_next(next)})


@router.post("/register", response_class=HTMLResponse)
async def register(
    request: Request,
    session: SessionDep,
    username: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    password2: Annotated[str, Form()] = "",
    next: Annotated[str, Form()] = "/list",
) -> Response:
    errors = []
    if not USERNAME_RE.fullmatch(username):
        errors.append("Имя — от 3 до 32 символов без пробелов: строчные латинские буквы, цифры и _")
    if len(password) < PASSWORD_MIN:
        errors.append(f"Пароль — не короче {PASSWORD_MIN} символов")
    if password != password2:
        errors.append("Пароли не совпадают")
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    if not errors:
        hashed = await run_in_threadpool(password_hash.hash, password)
        session.add(User(username=username, password_hash=hashed))
        # Занятость ловит уникальный индекс: так и гонка двух регистраций даёт 409, а не 500.
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            errors.append("Имя уже занято — выберите другое")
            status_code = status.HTTP_409_CONFLICT
        else:
            return signed_in(safe_next(next), username)
    context = {"next": safe_next(next), "username": username, "errors": errors}
    return templates.TemplateResponse(
        request, "auth/register.html", context, status_code=status_code
    )
