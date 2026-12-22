from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import auth, excel, generator, images, issues, javaapp, team, tg, todos, visualize
from app.config import settings
from app.db import SessionLocal
from app.web import add_error_handlers


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    for name in ("uploads", "imports"):
        await anyio.Path(settings.data_dir, name).mkdir(parents=True, exist_ok=True)
    async with SessionLocal() as session:
        await auth.ensure_default_user(session)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="ToDo", lifespan=lifespan)
    add_error_handlers(app)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    app.include_router(auth.router)
    app.include_router(excel.router)
    app.include_router(generator.router)
    app.include_router(images.router)
    app.include_router(issues.router)
    app.include_router(javaapp.router)
    app.include_router(todos.router)
    app.include_router(team.router)
    app.include_router(tg.router)
    app.include_router(visualize.router)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
