"""Aplicación FastAPI."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import DIR_STATIC, PLANTILLA_TAGS, get_settings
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

INDICE = DIR_STATIC / "index.html"


@app.get("/", include_in_schema=False)
async def raiz():
    """Sirve el frontend.

    La ruta se registra SIEMPRE, exista o no el archivo. Antes se registraba
    solo si `static/` estaba presente, y cuando el deploy no lo incluía la
    ruta simplemente no existía: el usuario veía un 404 genérico de FastAPI
    sin ninguna pista de qué faltaba. Un archivo ausente tiene que decir que
    está ausente.
    """
    if not INDICE.is_file():
        raise HTTPException(
            status_code=500,
            detail=(
                f"No se encontró {INDICE}. El deploy no incluyó la carpeta "
                "static/. Revisá `includeFiles` en vercel.json."
            ),
        )
    return FileResponse(INDICE)


if DIR_STATIC.is_dir():
    app.mount("/static", StaticFiles(directory=DIR_STATIC), name="static")


@app.get("/api/diagnostico", include_in_schema=False)
async def diagnostico():
    """Qué llegó al deploy. Es lo primero que hay que mirar cuando algo falla
    en Vercel y anda bien en local."""
    cfg = get_settings()
    return {
        "gemini_configurado": cfg.configurado,
        "modelo": cfg.gemini_model,
        "modelo_embeddings": cfg.gemini_embed_model,
        "frontend": INDICE.is_file(),
        "plantilla": PLANTILLA_TAGS.is_file(),
        "rutas": sorted(
            r.path for r in app.routes if getattr(r, "path", "").startswith("/api")
        ),
    }
