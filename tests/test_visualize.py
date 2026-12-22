from struct import unpack

import pytest

from app.models import Tag, Todo
from app.visualize import counts_by_tag

pytestmark = pytest.mark.anyio


async def test_chart_and_table_update_after_adding_tasks(client, db_session):
    empty = await client.get("/visualize.png")
    assert empty.status_code == 200
    assert empty.headers["content-type"] == "image/png"
    assert empty.headers["cache-control"] == "no-store"
    assert empty.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert unpack(">II", empty.content[16:24]) == (1200, 700)

    db_session.add_all(
        [
            Todo(title="Первая", tag=Tag.STUDY),
            Todo(title="Вторая", tag=Tag.STUDY),
            Todo(title="Личная", tag=Tag.PERSONAL),
        ]
    )
    await db_session.commit()
    assert await counts_by_tag(db_session) == {Tag.STUDY: 2, Tag.PERSONAL: 1, Tag.PLANS: 0}

    chart = await client.get("/visualize.png")
    assert chart.status_code == 200
    assert chart.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert chart.content != empty.content
    page = await client.get("/visualize")
    assert page.status_code == 200
    assert 'alt="Задачи по тегам: учёба — 2, личное — 1, планы — 0"' in page.text
    assert 'scope="row">учёба</th><td>2</td>' in page.text
    assert 'scope="row">планы</th><td>0</td>' in page.text


async def test_duplicate_images_show_one_thumbnail_per_group(client, db_session):
    most_used = "c" * 64 + ".png"
    also_used = "a" * 64 + ".png"
    unique = "b" * 64 + ".png"
    db_session.add_all(
        [
            Todo(title=f"Задача {index}", image=image)
            for index, image in enumerate(
                (also_used, unique, most_used, None, also_used, most_used, most_used)
            )
        ]
    )
    await db_session.commit()

    page = await client.get("/visualize")

    assert page.status_code == 200
    assert "Повторяющиеся картинки" in page.text
    assert page.text.count(f'src="/uploads/{most_used}"') == 1
    assert page.text.count(f'src="/uploads/{also_used}"') == 1
    assert f'src="/uploads/{unique}"' not in page.text
    first_group = page.text.index(f"/uploads/{most_used}")
    second_group = page.text.index(f"/uploads/{also_used}")
    assert first_group < second_group
    assert "<td data-num>3</td>" in page.text[first_group:second_group]
    assert "<td data-num>2</td>" in page.text[second_group:]


async def test_unique_images_do_not_count_as_duplicates(client, db_session):
    db_session.add(Todo(title="Уникальная картинка", image="b" * 64 + ".png"))
    await db_session.commit()

    page = await client.get("/visualize")

    assert page.status_code == 200
    assert "Повторяющихся картинок пока нет" in page.text
