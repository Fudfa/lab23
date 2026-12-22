from io import BytesIO
from typing import TypedDict

import squarify
from fastapi import APIRouter, Request, Response
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from app.db import SessionDep
from app.models import Tag, Todo
from app.web import templates

router = APIRouter()
COLORS = {Tag.STUDY: "#56c2ff", Tag.PERSONAL: "#59d499", Tag.PLANS: "#9c9c9d"}
BACKGROUND = "#040506"


class Tile(TypedDict):
    x: float
    y: float
    dx: float
    dy: float


async def counts_by_tag(session: SessionDep) -> dict[Tag, int]:
    result = await session.execute(select(Todo.tag, func.count()).group_by(Todo.tag))
    counts = dict(result.all())
    return {tag: counts.get(tag, 0) for tag in Tag}


def render_chart(counts: dict[Tag, int]) -> bytes:
    figure = Figure(figsize=(12, 7), dpi=100, facecolor=BACKGROUND)
    canvas = FigureCanvasAgg(figure)
    axes = figure.add_axes((0.025, 0.035, 0.95, 0.93))
    axes.set_axis_off()
    axes.set(xlim=(0, 1140), ylim=(0, 651))

    entries = sorted(
        ((tag, count) for tag, count in counts.items() if count),
        key=lambda entry: entry[1],
        reverse=True,
    )
    if entries:
        sizes = squarify.normalize_sizes([count for _, count in entries], 1140, 651)
        tiles: list[Tile] = squarify.squarify(sizes, 0, 0, 1140, 651)
        for (tag, count), tile in zip(entries, tiles, strict=True):
            x, y, width, height = tile["x"], tile["y"], tile["dx"], tile["dy"]
            box = Rectangle(
                (x, y), width, height, facecolor=COLORS[tag], edgecolor=BACKGROUND, linewidth=3
            )
            axes.add_patch(box)
            label = axes.text(
                x + width / 2,
                y + height / 2,
                f"{tag.value}\n{count}",
                ha="center",
                va="center",
                color=BACKGROUND,
                fontsize=max(1, min(26, width * 0.12, height * 0.26)),
                clip_on=True,
            )
            label.set_clip_path(box)
    else:
        axes.text(
            0.5,
            0.5,
            "Задач пока нет",
            color="white",
            fontsize=24,
            ha="center",
            va="center",
            transform=axes.transAxes,
        )
    buffer = BytesIO()
    canvas.print_png(buffer)
    return buffer.getvalue()


@router.get("/visualize")
async def visualize(request: Request, session: SessionDep) -> Response:
    counts = await counts_by_tag(session)
    task_count = func.count().label("task_count")
    duplicate_images = (
        await session.execute(
            select(Todo.image, task_count)
            .where(Todo.image.is_not(None))
            .group_by(Todo.image)
            .having(task_count > 1)
            .order_by(task_count.desc(), Todo.image)
        )
    ).all()
    alt = "Задачи по тегам: " + ", ".join(f"{tag.value} — {count}" for tag, count in counts.items())
    return templates.TemplateResponse(
        request,
        "visualize/index.html",
        {"counts": counts, "alt": alt, "duplicate_images": duplicate_images},
    )


@router.get("/visualize.png")
async def visualize_png(session: SessionDep) -> Response:
    counts = await counts_by_tag(session)
    png = await run_in_threadpool(render_chart, counts)
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})
