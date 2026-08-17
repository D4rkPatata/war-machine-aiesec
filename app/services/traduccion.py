"""Fase 2c — traducción del CV al inglés.

Solo corre si el CV no viene ya en inglés: un CV en inglés (el caso más común
en Global Talent) no gasta ninguna llamada extra.

Después de traducir, `_verificar` chequea en código que la traducción no haya
perdido ni inventado nada estructural. No valida el significado —eso es
imposible sin otro LLM— pero sí atrapa los dos modos de falla concretos: que
se coma elementos de una lista, y que cambie un número. Si detecta un
problema, restaura el dato original en vez de fallar: un campo sin traducir
es mucho menos grave que un dato alterado.
"""

from __future__ import annotations

import re

from ..logging_conf import LoggerCorrida
from ..prompts import traduccion as p
from ..schemas.cv import CVExtraido
from . import gemini

_RE_NUMERO = re.compile(r"(?<![A-Za-z0-9])\d+(?:[.,]\d+)*(?![A-Za-z0-9])")


def _numeros(texto: str) -> list[str]:
    return [re.sub(r"[.,]", "", n) for n in _RE_NUMERO.findall(texto or "")]


def _verificar(original: CVExtraido, traducido: CVExtraido, *, log: LoggerCorrida) -> CVExtraido:
    """Restaura del original todo lo que la traducción no debía tocar."""
    problemas: list[str] = []

    # Datos de contacto: nada de esto se traduce salvo el país.
    c_orig, c_trad = original.datos_contacto, traducido.datos_contacto
    for campo in ("nombre", "email", "telefono", "linkedin"):
        if getattr(c_trad, campo) != getattr(c_orig, campo):
            setattr(c_trad, campo, getattr(c_orig, campo))
            problemas.append(f"contacto.{campo}")

    # Las listas tienen que conservar su longitud y su orden.
    for campo in (
        "educacion", "experiencia_laboral", "voluntariados", "conocimientos",
        "idiomas", "soft_skills_mencionadas", "hard_skills_mencionadas",
    ):
        n_orig = len(getattr(original, campo))
        n_trad = len(getattr(traducido, campo))
        if n_orig != n_trad:
            problemas.append(f"{campo}: {n_orig} -> {n_trad}")
            setattr(traducido, campo, getattr(original, campo))

    # Empresas, instituciones y fechas se copian del original siempre: no se
    # traducen, así que cualquier diferencia es un error.
    for o, t in zip(original.experiencia_laboral, traducido.experiencia_laboral):
        t.empresa = o.empresa
        if len(t.logros) != len(o.logros):
            problemas.append(f"logros de {o.empresa}: {len(o.logros)} -> {len(t.logros)}")
            t.logros = list(o.logros)
    for o, t in zip(original.educacion, traducido.educacion):
        t.institucion = o.institucion
        t.tipo = o.tipo
    for o, t in zip(original.voluntariados, traducido.voluntariados):
        t.organizacion = o.organizacion
    for o, t in zip(original.idiomas, traducido.idiomas):
        t.nivel_cefr = o.nivel_cefr

    # Los números no pueden cambiar. Si cambian, se restaura el texto original
    # sin traducir: preferimos un logro en español a un logro con otra métrica.
    for o, t in zip(original.experiencia_laboral, traducido.experiencia_laboral):
        for i, (lo, lt) in enumerate(zip(o.logros, t.logros)):
            if sorted(_numeros(lo)) != sorted(_numeros(lt)):
                problemas.append(f"números en logro de {o.empresa}")
                t.logros[i] = lo
        if sorted(_numeros(o.descripcion)) != sorted(_numeros(t.descripcion)):
            problemas.append(f"números en descripción de {o.empresa}")
            t.descripcion = o.descripcion

    if problemas:
        log.fase_error(
            "2c", "la traducción alteró datos y fueron restaurados",
            total=len(problemas), detalle=" ; ".join(problemas[:5]),
        )
    return traducido


async def a_ingles(cv: CVExtraido, *, log: LoggerCorrida) -> CVExtraido:
    traducido = await gemini.generar_json(
        schema=CVExtraido,
        system=p.SYSTEM,
        partes=[p.prompt(cv)],
        log=log,
        etiqueta="2c-traduccion",
        # Traducir es una tarea con una sola respuesta correcta.
        temperatura=0.0,
    )
    traducido = _verificar(cv, traducido, log=log)
    log.fase(
        "2c",
        "CV traducido al inglés",
        experiencias=len(traducido.experiencia_laboral),
        conocimientos=len(traducido.conocimientos),
    )
    return traducido
