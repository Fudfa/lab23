"""Java-приложение (ЛР3, спека 045): клиент каталога и страница /java. Java подменяется MockTransport."""

import re
from datetime import UTC, datetime
from urllib.parse import parse_qs

import httpx
import pytest

from app import javaapp
from app.web import NAV

pytestmark = pytest.mark.anyio

HTML = {"Accept": "text/html"}
JSON = {"Accept": "application/json"}


def item(name="Кофе", price=150.0, shelf_life_seconds=0, created_at="2026-12-22T10:00:00Z"):
    return {
        "name": name,
        "price": price,
        "shelf_life_seconds": shelf_life_seconds,
        "created_at": created_at,
    }


class FakeJava:
    """Каталог в памяти: отвечает как CatalogServer и запоминает запросы."""

    def __init__(self, count=0):
        self.products = [item(f"Товар {i}", price=i * 10.0) for i in range(count, 0, -1)]
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method == "POST":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            product = item(
                form["name"],
                float(form["price"]),
                int(form["shelf_life_seconds"]),
                "2026-12-22T11:00:00Z",
            )
            self.products.insert(0, product)
            return httpx.Response(201, json=product)
        limit = int(request.url.params["limit"])
        page = int(request.url.params["page"])
        items = self.products[(page - 1) * limit : page * limit]
        return httpx.Response(
            200, json={"total": len(self.products), "page": page, "limit": limit, "items": items}
        )


def java_client(handler):
    return httpx.AsyncClient(base_url="http://java-app", transport=httpx.MockTransport(handler))


def use_java(app, handler):
    async def override():
        async with java_client(handler) as client:
            yield client

    app.dependency_overrides[javaapp.get_java_client] = override


def table_names(html: str) -> list[str]:
    body = html.split("<tbody>")[1].split("</tbody>", maxsplit=1)[0]
    return re.findall(r"<tr>\s*<td>([^<]+)</td>", body)


# ---------- клиент ----------


async def test_client_passes_limit_and_page_and_parses_page():
    fake = FakeJava(count=3)
    async with java_client(fake) as client:
        result = await javaapp.list_products(client, limit=2, page=2)

    assert fake.requests[0].url.path == "/products"
    assert dict(fake.requests[0].url.params) == {"limit": "2", "page": "2"}
    assert result.total == 3
    assert [p.name for p in result.items] == ["Товар 1"]
    assert result.items[0].created_at == datetime(2026, 12, 22, 10, tzinfo=UTC)


async def test_client_adds_product_as_form():
    fake = FakeJava()
    async with java_client(fake) as client:
        product = await javaapp.add_product(client, "Вода", 60.5, 3600)

    sent = parse_qs(fake.requests[0].content.decode())
    assert fake.requests[0].method == "POST"
    assert sent == {"name": ["Вода"], "price": ["60.5"], "shelf_life_seconds": ["3600"]}
    assert product.name == "Вода"
    assert fake.products[0]["name"] == "Вода"


def test_created_at_is_converted_to_utc():
    product = javaapp.Product.model_validate(item(created_at="2026-12-22T13:00:00+03:00"))
    assert product.created_at == datetime(2026, 12, 22, 10, tzinfo=UTC)
    assert product.created_at.utcoffset().total_seconds() == 0


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(0, "без срока"), (86_400 * 3, "3 дн."), (7_200, "2 ч"), (120, "2 мин"), (61, "61 с")],
)
def test_shelf_life_text(seconds, text):
    assert javaapp.Product.model_validate(item(shelf_life_seconds=seconds)).shelf_life_text == text


def refuse(_request):
    raise httpx.ConnectError("нет соединения")


@pytest.mark.parametrize(
    ("handler", "message"),
    [
        (refuse, "недоступно"),
        (lambda r: httpx.Response(500, json={"detail": "сбой"}), "ответило 500"),
        (lambda r: httpx.Response(400, json={"detail": "limit: целое"}), "limit: целое"),
        (lambda r: httpx.Response(400, text="плохо"), "ответило 400"),
        (lambda r: httpx.Response(200, text="не json"), "Неожиданный ответ"),
        (lambda r: httpx.Response(200, json={"items": "нет"}), "Неожиданный ответ"),
        (lambda r: httpx.Response(200, json={"total": -1, "items": []}), "Неожиданный ответ"),
        (
            lambda r: httpx.Response(
                200, json={"total": 1, "items": [item(created_at="2026-12-22T10:00:00")]}
            ),
            "Неожиданный ответ",
        ),
    ],
)
async def test_client_errors_become_java_app_error(handler, message):
    async with java_client(handler) as client:
        with pytest.raises(javaapp.JavaAppError, match=message):
            await javaapp.list_products(client, 10, 1)


async def test_add_rejects_unexpected_answer():
    async with java_client(lambda r: httpx.Response(201, json={"name": "x"})) as client:
        with pytest.raises(javaapp.JavaAppError, match="Неожиданный ответ"):
            await javaapp.add_product(client, "x", 1.0, 0)


# ---------- страница ----------


def test_java_page_is_in_nav():
    assert ("/java", "Java") in NAV


async def test_page_shows_products_with_limit_and_page(app, client):
    fake = FakeJava(count=12)
    use_java(app, fake)

    response = await client.get("/java?limit=5&page=2", headers=HTML)

    assert response.status_code == 200
    assert table_names(response.text) == [f"Товар {i}" for i in range(7, 2, -1)]
    assert dict(fake.requests[0].url.params) == {"limit": "5", "page": "2"}
    assert "Товаров: 12" in response.text
    assert 'aria-label="Страницы каталога"' in response.text
    assert "Страница 2 из 3" in response.text
    assert 'href="/java?limit=5&amp;page=1"' in response.text
    assert 'href="/java?limit=5&amp;page=3"' in response.text
    assert "<option selected>5</option>" in response.text
    assert '<td class="num">70.00</td>' in response.text
    assert '<time datetime="2026-12-22T10:00:00Z">' in response.text


async def test_page_defaults_to_ten(app, client):
    fake = FakeJava(count=12)
    use_java(app, fake)

    response = await client.get("/java", headers=HTML)

    assert len(table_names(response.text)) == 10
    assert dict(fake.requests[0].url.params) == {"limit": "10", "page": "1"}


@pytest.mark.parametrize("query", ["page=0", "page=x", "limit=0", "limit=101"])
async def test_page_rejects_bad_limit_and_page(app, client, query):
    fake = FakeJava(count=1)
    use_java(app, fake)

    response = await client.get(f"/java?{query}", headers=JSON)

    assert response.status_code == 422
    assert fake.requests == []


async def test_page_after_end_redirects_to_last(app, client):
    use_java(app, FakeJava(count=12))

    response = await client.get("/java?limit=5&page=9", headers=HTML)

    assert response.status_code == 303
    assert response.headers["location"] == "/java?limit=5&page=3"


async def test_empty_catalog(client):
    response = await client.get("/java", headers=HTML)

    assert response.status_code == 200
    assert "В каталоге пока нет товаров." in response.text


async def test_page_when_java_is_down(app, client):
    use_java(app, refuse)

    response = await client.get("/java", headers=HTML)

    assert response.status_code == 502
    assert javaapp.UNAVAILABLE in response.text
    assert '<footer class="site-footer">' in response.text


async def test_guest_sees_login_link_and_user_sees_form(app, client, auth_client):
    use_java(app, FakeJava(count=1))

    guest = (await client.get("/java?limit=5", headers=HTML)).text
    signed = (await auth_client.get("/java?limit=5", headers=HTML)).text

    assert 'action="/java" method="post"' not in guest
    assert 'href="/login?next=/java%3Flimit%3D5"' in guest
    assert 'action="/java" method="post" data-method="POST" data-next="/java?limit=5"' in signed
    for field in ("product-name", "product-price", "product-shelf-life"):
        assert f'<label for="{field}">' in signed


async def test_page_escapes_product_name(app, client):
    use_java(app, lambda r: httpx.Response(200, json={"total": 1, "items": [item("<b>x</b>")]}))

    response = await client.get("/java", headers=HTML)

    assert "&lt;b&gt;x&lt;/b&gt;" in response.text
    assert "<b>x</b>" not in response.text


# ---------- добавление ----------


async def test_add_product(app, auth_client):
    fake = FakeJava(count=2)
    use_java(app, fake)

    response = await auth_client.post(
        "/java",
        data={"name": "  Хот-дог  ", "price": "220", "shelf_life_seconds": "86400"},
        headers=JSON,
    )

    assert response.status_code == 201
    assert response.json() == item("Хот-дог", 220.0, 86400, "2026-12-22T11:00:00Z")
    assert fake.products[0]["name"] == "Хот-дог"
    page = await auth_client.get("/java?limit=1", headers=HTML)
    assert table_names(page.text) == ["Хот-дог"]


@pytest.mark.parametrize(
    "form",
    [
        {"price": "1"},
        {"name": "x"},
        {"name": "x" * 101, "price": "1"},
        {"name": "x", "price": "-1"},
        {"name": "x", "price": "1000001"},
        {"name": "x", "price": "nan"},
        {"name": "x", "price": "abc"},
        {"name": "x", "price": "1", "shelf_life_seconds": "-1"},
        {"name": "x", "price": "1", "shelf_life_seconds": "315360001"},
    ],
)
async def test_add_rejects_bad_form(app, auth_client, form):
    fake = FakeJava()
    use_java(app, fake)

    response = await auth_client.post("/java", data=form, headers=JSON)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    assert fake.requests == []


async def test_add_rejects_blank_name(app, auth_client):
    fake = FakeJava()
    use_java(app, fake)

    response = await auth_client.post("/java", data={"name": "   ", "price": "1"}, headers=JSON)

    assert response.status_code == 422
    assert response.json() == {"detail": "Введите название товара."}
    assert fake.requests == []


async def test_add_requires_login(app, client):
    fake = FakeJava()
    use_java(app, fake)

    response = await client.post("/java", data={"name": "x", "price": "1"}, headers=JSON)

    assert response.status_code == 401
    assert fake.requests == []


async def test_add_when_java_is_down(app, auth_client):
    use_java(app, refuse)

    response = await auth_client.post("/java", data={"name": "x", "price": "1"}, headers=JSON)

    assert response.status_code == 502
    assert response.json() == {"detail": javaapp.UNAVAILABLE}
