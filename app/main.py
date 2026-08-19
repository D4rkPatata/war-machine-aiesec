"""Aplicación FastAPI.

En Vercel esta app atiende SOLO `/api/*`. El frontend lo sirve Vercel como
archivo estático desde `public/`, sin pasar por la función — es el patrón que
ya funcionaba en `main`, y el que se rompió al mandar todo a la función.

La ruta `/` de acá existe para desarrollo local (`uvicorn app.main:app`),
donde no hay CDN que sirva `public/`.
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from .config import DIR_PUBLIC, get_settings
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

INDICE = DIR_PUBLIC / "index.html"


@app.get("/", include_in_schema=False)
async def raiz():
    """Frontend para desarrollo local. En Vercel lo sirve la CDN.

    La ruta se registra SIEMPRE, exista o no el archivo. Antes se registraba
    solo si la carpeta estaba presente, y cuando faltaba la ruta simplemente
    no existía: se veía un 404 genérico sin ninguna pista de qué pasaba. Un
    archivo ausente tiene que decir que está ausente.
    """
    if not INDICE.is_file():
        raise HTTPException(
            status_code=500,
            detail=f"No se encontró {INDICE}.",
        )
    return FileResponse(INDICE)
