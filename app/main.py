"""Aplicación FastAPI."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import DIR_STATIC
from .logging_conf import configurar
from .routers import pipeline

configurar()

app = FastAPI(
    title="War Machine · CV Matcher IA",
    description=(
        "Adapta un CV a una oportunidad concreta usando solo información que "
        "ya existe en el CV original, y devuelve preguntas de mejora."
    ),
    version="2.0.0",
)

app.include_router(pipeline.router)


if DIR_STATIC.is_dir():

    @app.get("/", include_in_schema=False)
    async def raiz():
        return FileResponse(DIR_STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=DIR_STATIC), name="static")
