"""Картинки задач (SPEC §9 D3): загрузка, дубликаты, выбор, раздача файлов."""

import hashlib
import os

import pytest

from app.images import MAX_BYTES, uploaded_images
from tests.helpers import make_png

pytestmark = pytest.mark.anyio

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"><rect width="8" height="8"/></svg>'


async def upload(http, todo_id, content, filename="pic.png", next_url="/list?page=2"):
    return await http.post(
        f"/todos/{todo_id}/image",
        files={"file": (filename, content, "application/octet-stream")},
        data={"next": next_url},
    )


def png_name(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest() + ".png"


async def test_upload_png_stores_file_and_sets_image(
    auth_client, db_session, todo_factory, data_dir
):
    todo = await todo_factory(title="с картинкой")
    content = make_png()

    response = await upload(auth_client, todo.id, content)

    assert response.status_code == 303
    assert response.headers["location"] == f"/todos/{todo.id}?next=%2Flist%3Fpage%3D2"
    name = png_name(content)
    assert (data_dir / "uploads" / name).read_bytes() == content
    await db_session.refresh(todo)
    assert todo.image == name


async def test_same_picture_twice_keeps_one_file_and_reports_duplicate(
    auth_client, db_session, todo_factory, data_dir
):
    first = await todo_factory(title="первая")
    second = await todo_factory(title="вторая")
    content = make_png(color=(0, 128, 255))

    await upload(auth_client, first.id, content)
    response = await upload(auth_client, second.id, content)

    assert response.status_code == 303
    assert response.headers["location"].endswith(f"&dup={first.id}")
    assert [path.name for path in (data_dir / "uploads").iterdir()] == [png_name(content)]
    await db_session.refresh(second)
    assert second.image == png_name(content)


@pytest.mark.parametrize(
    ("content", "filename"),
    [
        (b"just some text", "notes.txt"),
        (SVG, "drawing.svg"),
        (make_png()[:20], "broken.png"),
    ],
)
async def test_not_an_image_is_rejected(
    auth_client, db_session, todo_factory, data_dir, content, filename
):
    todo = await todo_factory(title="без картинки")

    response = await upload(auth_client, todo.id, content, filename)

    assert response.status_code == 422
    assert "Нужна картинка PNG, JPEG, GIF или WEBP" in response.text
    assert not any((data_dir / "uploads").iterdir())
    await db_session.refresh(todo)
    assert todo.image is None


async def test_file_over_5_mb_is_rejected(auth_client, db_session, todo_factory, data_dir):
    todo = await todo_factory(title="большой файл")

    response = await upload(auth_client, todo.id, b"\0" * (MAX_BYTES + 1))

    assert response.status_code == 413
    assert "Файл больше 5 МБ" in response.text
    assert not any((data_dir / "uploads").iterdir())
    await db_session.refresh(todo)
    assert todo.image is None


async def test_upload_without_file_is_rejected(auth_client, todo_factory, data_dir):
    todo = await todo_factory(title="без файла")

    response = await auth_client.post(f"/todos/{todo.id}/image", data={"next": "/list"})

    assert response.status_code == 422


async def test_upload_to_missing_todo_is_404(auth_client, data_dir):
    response = await upload(auth_client, 999_999, make_png())

    assert response.status_code == 404
    assert not any((data_dir / "uploads").iterdir())


async def test_upload_requires_login(client, db_session, todo_factory, data_dir):
    todo = await todo_factory(title="чужая")

    response = await upload(client, todo.id, make_png())

    assert response.status_code == 401
    await db_session.refresh(todo)
    assert todo.image is None


async def test_open_redirect_in_next_is_replaced(auth_client, todo_factory, data_dir):
    todo = await todo_factory(title="next")

    response = await upload(auth_client, todo.id, make_png(), next_url="https://evil.com")

    assert response.headers["location"] == f"/todos/{todo.id}?next=%2Flist"


async def test_select_previous_upload(auth_client, db_session, todo_factory, data_dir):
    todo = await todo_factory(title="выбор")
    content = make_png(color=(10, 20, 30))
    name = png_name(content)
    (data_dir / "uploads" / name).write_bytes(content)

    response = await auth_client.post(
        f"/todos/{todo.id}/image/select", data={"image": name, "next": "/list"}
    )

    assert response.status_code == 303
    assert response.headers["location"] == f"/todos/{todo.id}?next=%2Flist"
    await db_session.refresh(todo)
    assert todo.image == name


@pytest.mark.parametrize(
    ("image", "message"),
    [
        ("../../etc/passwd", "Неверное имя картинки"),
        ("a" * 64 + ".svg", "Неверное имя картинки"),
        ("", "Неверное имя картинки"),
        ("b" * 64 + ".png", "Картинка не найдена"),
    ],
)
async def test_select_rejects_bad_or_missing_names(
    auth_client, db_session, todo_factory, data_dir, image, message
):
    todo = await todo_factory(title="плохой выбор")

    response = await auth_client.post(f"/todos/{todo.id}/image/select", data={"image": image})

    assert response.status_code == 422
    assert message in response.text
    await db_session.refresh(todo)
    assert todo.image is None


async def test_select_missing_todo_is_404_and_requires_login(client, auth_client, data_dir):
    name = "c" * 64 + ".png"
    (data_dir / "uploads" / name).write_bytes(make_png())

    missing = await auth_client.post("/todos/999999/image/select", data={"image": name})
    anonymous = await client.post("/todos/1/image/select", data={"image": name})

    assert missing.status_code == 404
    assert anonymous.status_code == 401


async def test_uploaded_file_is_served_and_names_are_checked(client, data_dir):
    content = make_png()
    name = png_name(content)
    (data_dir / "uploads" / name).write_bytes(content)

    served = await client.get(f"/uploads/{name}")
    missing = await client.get(f"/uploads/{'d' * 64}.png")
    bad = await client.get("/uploads/..%2F..%2Fetc%2Fpasswd")

    assert served.status_code == 200
    assert served.content == content
    assert served.headers["content-type"] == "image/png"
    assert missing.status_code == 404
    assert bad.status_code == 404


async def test_todo_page_shows_image_upload_form_and_duplicate_notice(
    auth_client, db_session, todo_factory, data_dir
):
    todo = await todo_factory(title="Отпуск")
    content = make_png()
    await upload(auth_client, todo.id, content)

    html = (await auth_client.get(f"/todos/{todo.id}?dup=3,7,x")).text

    assert f'src="/uploads/{png_name(content)}"' in html
    assert 'alt="Картинка задачи „Отпуск“"' in html
    assert 'accept="image/png,image/jpeg,image/gif,image/webp"' in html
    assert 'action="/todos/' in html
    assert "Такая картинка уже есть в задачах" in html
    assert '<a href="/todos/3">#3</a>' in html
    assert '<a href="/todos/7">#7</a>' in html
    assert 'value="' + png_name(content) + '" checked' in html


async def test_todo_page_for_anonymous_has_no_upload_form(client, todo_factory, data_dir):
    todo = await todo_factory(title="Гость")

    html = (await client.get(f"/todos/{todo.id}")).text

    assert "У задачи нет картинки" in html
    assert 'type="file"' not in html


SAME_IMAGE = "Такая же картинка есть в других задачах"


async def share_image(db_session, name, *todos):
    for todo in todos:
        todo.image = name
    await db_session.commit()


async def test_todo_page_lists_other_todos_with_same_uploaded_image(
    auth_client, todo_factory, data_dir
):
    first = await todo_factory(title="Купить хлеб")
    second = await todo_factory(title="Сходить в банк")
    other = await todo_factory(title="Другая картинка")
    content = make_png(color=(10, 20, 30))
    await upload(auth_client, first.id, content)
    await upload(auth_client, second.id, content)
    await upload(auth_client, other.id, make_png(color=(200, 100, 0)))

    html = (await auth_client.get(f"/todos/{second.id}")).text

    assert f"{SAME_IMAGE} (1):" in html
    assert f'<a href="/todos/{first.id}">#{first.id}</a> Купить хлеб' in html
    assert f'<a href="/todos/{second.id}">' not in html
    assert f'<a href="/todos/{other.id}">' not in html


async def test_same_image_block_is_visible_to_guest(client, db_session, todo_factory, data_dir):
    first = await todo_factory(title="Первая")
    second = await todo_factory(title="Вторая")
    await share_image(db_session, png_name(make_png()), first, second)

    html = (await client.get(f"/todos/{first.id}")).text

    assert f'<a href="/todos/{second.id}">#{second.id}</a> Вторая' in html


@pytest.mark.parametrize("shared", [False, True])
async def test_no_same_image_block_without_image_or_for_unique_image(
    client, db_session, todo_factory, data_dir, shared
):
    todo = await todo_factory(title="Одна")
    if shared:
        await share_image(db_session, png_name(make_png()), todo)

    html = (await client.get(f"/todos/{todo.id}")).text

    assert SAME_IMAGE not in html


async def test_same_image_block_shows_first_20_and_counts_the_rest(
    client, db_session, todo_factory, data_dir
):
    todos = [await todo_factory(title=f"Задача {number}") for number in range(23)]
    await share_image(db_session, png_name(make_png()), *todos)

    html = (await client.get(f"/todos/{todos[0].id}")).text

    assert f"{SAME_IMAGE} (22):" in html
    assert html.count('<a href="/todos/') == 20
    assert f'<a href="/todos/{todos[1].id}">' in html
    assert f'<a href="/todos/{todos[20].id}">' in html
    assert f'<a href="/todos/{todos[21].id}">' not in html
    assert "…и ещё 2" in html


async def test_same_image_titles_are_escaped_and_truncated(
    client, db_session, todo_factory, data_dir
):
    current = await todo_factory(title="Текущая")
    script = await todo_factory(title="<script>alert(1)</script>")
    long = await todo_factory(title="я" * 200)
    await share_image(db_session, png_name(make_png()), current, script, long)

    html = (await client.get(f"/todos/{current.id}")).text

    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "я" * 200 not in html
    assert "я" * 77 + "..." in html


async def test_same_image_block_gives_way_to_upload_notice(
    client, db_session, todo_factory, data_dir
):
    first = await todo_factory(title="Первая")
    second = await todo_factory(title="Вторая")
    await share_image(db_session, png_name(make_png()), first, second)

    html = (await client.get(f"/todos/{first.id}?dup={second.id}")).text

    assert "Такая картинка уже есть в задачах" in html
    assert SAME_IMAGE not in html


async def test_viewing_todo_page_does_not_change_image(client, db_session, todo_factory, data_dir):
    first = await todo_factory(title="Первая")
    second = await todo_factory(title="Вторая")
    name = png_name(make_png())
    await share_image(db_session, name, first, second)

    await client.get(f"/todos/{first.id}")

    await db_session.refresh(first)
    await db_session.refresh(second)
    assert (first.image, second.image) == (name, name)


async def test_uploaded_images_lists_newest_first_and_skips_foreign_files(data_dir):
    older = "a" * 64 + ".png"
    newer = "b" * 64 + ".jpg"
    for name, moment in ((older, 1_000_000), (newer, 2_000_000)):
        path = data_dir / "uploads" / name
        path.write_bytes(b"x")
        os.utime(path, (moment, moment))
    (data_dir / "uploads" / "notes.txt").write_text("x")
    (data_dir / "uploads" / f".{older}.tmp").write_text("x")

    assert await uploaded_images() == [newer, older]


@pytest.mark.parametrize(
    "dup",
    ["²", "١", "-1", "0", "99999999999", "2147483648", "abc", ",,", "1.5", " 3"],
)
async def test_bad_dup_parts_are_dropped_without_error(client, todo_factory, data_dir, dup):
    todo = await todo_factory(title="dup")

    response = await client.get(f"/todos/{todo.id}", params={"dup": dup})

    assert response.status_code == 200
    assert "Такая картинка уже есть в задачах" not in response.text


async def test_good_dup_parts_survive_next_to_bad_ones(client, todo_factory, data_dir):
    todo = await todo_factory(title="dup")

    html = (
        await client.get(f"/todos/{todo.id}", params={"dup": "²,99999999999,3,2147483647"})
    ).text

    assert '<a href="/todos/3">#3</a>' in html
    assert '<a href="/todos/2147483647">#2147483647</a>' in html
    assert "/todos/99999999999" not in html


async def test_upload_grid_only_for_signed_in_user(client, auth_client, todo_factory, data_dir):
    todo = await todo_factory(title="Сетка")
    (data_dir / "uploads" / ("c" * 64 + ".png")).write_bytes(make_png())

    assert "Или выберите загруженную раньше" in (await auth_client.get(f"/todos/{todo.id}")).text
    assert "Или выберите загруженную раньше" not in (await client.get(f"/todos/{todo.id}")).text
