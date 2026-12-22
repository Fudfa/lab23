"""Java-приложение (ЛР3, спека 045): клиент каталога товаров и страница /java."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Form, Query, Request, status
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import AwareDatetime, BaseModel, Field, ValidationError, field_validator

from app.auth import CurrentUser
from app.config import settings
from app.web import templates, url_with

JAVA_TIMEOUT = 5.0
NAME_MAX = 100
PRICE_MAX = 1_000_000
SHELF_LIFE_MAX = 315_360_000  # 10 лет в секундах, как в CatalogServer
LIMITS = (5, 10, 20, 50, 100)
UNAVAILABLE = "Java-приложение недоступно. Попробуйте позже."
UNEXPECTED = "Неожиданный ответ Java-приложения."

router = APIRouter()


class Product(BaseModel):
    name: str
    price: float
    shelf_life_seconds: int = Field(ge=0)
    created_at: AwareDatetime

    @field_validator("created_at")
    @classmethod
    def _to_utc(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)

    @property
    def shelf_life_text(self) -> str:
        seconds = self.shelf_life_seconds
        if seconds == 0:
            return "без срока"
        for unit, label in ((86_400, "дн."), (3_600, "ч"), (60, "мин")):
            if seconds % unit == 0:
                return f"{seconds // unit} {label}"
        return f"{seconds} с"


class ProductPage(BaseModel):
    total: int = Field(ge=0)
    items: list[Product]


class JavaAppError(Exception):
    pass


async def get_java_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=settings.java_app_url, timeout=JAVA_TIMEOUT) as client:
        yield client


JavaClient = Annotated[httpx.AsyncClient, Depends(get_java_client)]


async def _request(
    client: httpx.AsyncClient,
    method: str,
    params: dict[str, int] | None = None,
    data: dict[str, str] | None = None,
) -> object:
    try:
        response = await client.request(method, "/products", params=params, data=data)
    except httpx.HTTPError as error:
        raise JavaAppError(UNAVAILABLE) from error
    if response.is_error:
        detail = None
        if response.status_code == status.HTTP_400_BAD_REQUEST:
            try:
                detail = response.json().get("detail")
            except (ValueError, AttributeError):
                detail = None
        if isinstance(detail, str):
            raise JavaAppError(f"Java-приложение отклонило запрос: {detail}")
        raise JavaAppError(f"Java-приложение ответило {response.status_code}.")
    try:
        return response.json()
    except ValueError as error:
        raise JavaAppError(UNEXPECTED) from error


async def list_products(client: httpx.AsyncClient, limit: int, page: int) -> ProductPage:
    """Страница каталога: новые товары первыми, total — всего товаров."""
    payload = await _request(client, "GET", params={"limit": limit, "page": page})
    try:
        return ProductPage.model_validate(payload)
    except ValidationError as error:
        raise JavaAppError(UNEXPECTED) from error


async def add_product(
    client: httpx.AsyncClient, name: str, price: float, shelf_life_seconds: int
) -> Product:
    payload = await _request(
        client,
        "POST",
        data={"name": name, "price": str(price), "shelf_life_seconds": str(shelf_life_seconds)},
    )
    try:
        return Product.model_validate(payload)
    except ValidationError as error:
        raise JavaAppError(UNEXPECTED) from error


@router.get("/java")
async def java_page(
    request: Request,
    client: JavaClient,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
) -> Response:
    context: dict[str, object] = {
        "page": page,
        "pages": 1,
        "limit": limit,
        "limits": LIMITS,
        "products": [],
        "total": 0,
        "name_max": NAME_MAX,
        "price_max": PRICE_MAX,
        "shelf_life_max": SHELF_LIFE_MAX,
        "pagination_label": "Страницы каталога",
    }
    try:
        result = await list_products(client, limit, page)
    except JavaAppError as error:
        context["error"] = str(error)
        return templates.TemplateResponse(
            request, "javaapp/index.html", context, status_code=status.HTTP_502_BAD_GATEWAY
        )
    pages = max(1, (result.total + limit - 1) // limit)
    if page > pages:
        return RedirectResponse(url_with(request, page=pages), status.HTTP_303_SEE_OTHER)
    context.update(products=result.items, total=result.total, pages=pages)
    return templates.TemplateResponse(request, "javaapp/index.html", context)


@router.post("/java", status_code=status.HTTP_201_CREATED)
async def java_add(
    _user: CurrentUser,
    client: JavaClient,
    name: Annotated[str, Form(max_length=NAME_MAX)],
    price: Annotated[float, Form(ge=0, le=PRICE_MAX)],
    shelf_life_seconds: Annotated[int, Form(ge=0, le=SHELF_LIFE_MAX)] = 0,
) -> JSONResponse:
    name = name.strip()
    if not name:
        return JSONResponse(
            {"detail": "Введите название товара."}, status.HTTP_422_UNPROCESSABLE_CONTENT
        )
    try:
        product = await add_product(client, name, price, shelf_life_seconds)
    except JavaAppError as error:
        return JSONResponse({"detail": str(error)}, status.HTTP_502_BAD_GATEWAY)
    return JSONResponse(product.model_dump(mode="json"), status.HTTP_201_CREATED)
