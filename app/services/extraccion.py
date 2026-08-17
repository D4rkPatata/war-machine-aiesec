"""Fase 2 — extracción estructurada a JSON.

Las dos llamadas (CV y oportunidad) son independientes, así que van en
paralelo con asyncio.gather: la latencia de la fase es la de la más lenta, no
la suma. Son 2 de las ~6 llamadas por corrida.
"""

from __future__ import annotations

import asyncio

from ..config import get_settings
from ..logging_conf import LoggerCorrida
from ..prompts import extraccion as p
from ..schemas.cv import CVExtraido
from ..schemas.oportunidad import OportunidadExtraida
from . import gemini
from .parsing import CVCrudo


async def extraer_cv(crudo: CVCrudo, *, log: LoggerCorrida) -> CVExtraido:
    # Para PDFs, `partes()` devuelve el binario + la instrucción de leerlo por
    # disposición visual. Para texto plano, arma el prompt normal.
    partes = (
        crudo.partes()
        if crudo.parte_binaria is not None
        else [p.prompt_cv(crudo.texto)]
    )

    cv = await gemini.generar_json(
        schema=CVExtraido,
        system=p.SYSTEM_CV,
        partes=partes,
        log=log,
        etiqueta="2a-cv",
        # Extracción literal: la temperatura tiene que ser lo más baja posible.
        temperatura=0.0,
    )
    log.fase(
        "2a",
        "CV extraído",
        experiencias=len(cv.experiencia_laboral),
        educacion=len(cv.educacion),
        voluntariados=len(cv.voluntariados),
        conocimientos=len(cv.conocimientos),
        idiomas=len(cv.idiomas),
        roles_aiesec=",".join(cv.perfil_aiesecer.roles_detectados) or "-",
    )
    return cv


async def extraer_oportunidad(
    texto: str, nombre: str = "", *, log: LoggerCorrida
) -> OportunidadExtraida:
    cfg = get_settings()
    jd = await gemini.generar_json(
        schema=OportunidadExtraida,
        system=p.SYSTEM_JD,
        partes=[p.prompt_jd(texto[: cfg.max_chars_oportunidad], nombre)],
        log=log,
        etiqueta="2b-jd",
        temperatura=0.0,
    )
    log.fase(
        "2b",
        "Oportunidad extraída",
        puesto=jd.titulo_puesto[:40],
        obligatorios=len(jd.requisitos_obligatorios),
        deseables=len(jd.requisitos_deseables),
        responsabilidades=len(jd.responsabilidades),
    )
    return jd


async def extraer_todo(
    crudo: CVCrudo, texto_oportunidad: str, nombre_oportunidad: str = "",
    *, log: LoggerCorrida,
) -> tuple[CVExtraido, OportunidadExtraida]:
    log.fase(2, "extrayendo CV y oportunidad en paralelo")
    cv, jd = await asyncio.gather(
        extraer_cv(crudo, log=log),
        extraer_oportunidad(texto_oportunidad, nombre_oportunidad, log=log),
    )
    return cv, jd
