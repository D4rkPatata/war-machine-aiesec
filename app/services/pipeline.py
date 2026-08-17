"""Orquestador de las 7 fases.

Se parte en dos mitades que corresponden a los dos endpoints:

  analizar()  Fases 1-3   ~10s   parsing, extracción, matching
  generar()   Fases 4-7   ~30s   redacción, validación, feedback, docx

El corte está ahí por el timeout de la función serverless y porque da un
punto natural de progreso en la UI. El estado intermedio viaja por el
navegador: son los datos del propio CV del usuario y no hay base de datos.

El loop de reintentos del validador vive acá y no dentro de la Fase 5, porque
reintentar significa volver a ejecutar la Fase 4: es una decisión de
orquestación, no de validación.
"""

from __future__ import annotations

import asyncio

from ..config import get_settings
from ..idioma import detectar
from ..logging_conf import LoggerCorrida
from ..schemas.cv import CVExtraido
from ..schemas.feedback import PaqueteFeedback
from ..schemas.generacion import CVGenerado
from ..schemas.matching import ResultadoMatching
from ..schemas.oportunidad import OportunidadExtraida
from ..schemas.validacion import ResultadoValidacion
from . import (
    extraccion, feedback, generacion, matching, render, traduccion, validacion,
)
from .parsing import CVCrudo


async def analizar(
    crudo: CVCrudo,
    texto_oportunidad: str,
    nombre_oportunidad: str = "",
    *,
    log: LoggerCorrida,
) -> tuple[CVExtraido, OportunidadExtraida, ResultadoMatching, list[str]]:
    """Fases 1-3. La Fase 1 ya corrió: llega en `crudo`."""
    cv, jd = await extraccion.extraer_todo(
        crudo, texto_oportunidad, nombre_oportunidad, log=log
    )

    # Fase 2c — el CV de salida va siempre en inglés, y el matcher compara
    # palabra por palabra: los dos lados tienen que estar en el mismo idioma.
    # La oportunidad ya se extrae en inglés; el CV se traduce solo si hace
    # falta, así que un CV que ya viene en inglés no gasta una llamada.
    if detectar(crudo.texto) == "es":
        log.fase("2c", "el CV está en español, se traduce al inglés")
        cv = await traduccion.a_ingles(cv, log=log)
    else:
        log.fase("2c", "el CV ya está en inglés, se omite la traducción")

    resultado_matching = await matching.ejecutar(cv, jd, log=log)

    avisos = list(crudo.avisos)
    if not jd.requisitos_obligatorios and not jd.responsabilidades:
        avisos.append(
            "La descripción de la oportunidad es muy breve: mientras más "
            "detalle pegues, mejor queda el CV adaptado."
        )
    if not cv.experiencia_laboral:
        avisos.append(
            "No se detectó experiencia laboral en el CV. Si tenés, revisá que "
            "esté en una sección claramente identificada."
        )
    return cv, jd, resultado_matching, avisos


async def generar_cv_validado(
    cv: CVExtraido,
    jd: OportunidadExtraida,
    resultado_matching: ResultadoMatching,
    *,
    log: LoggerCorrida,
) -> tuple[CVGenerado, ResultadoValidacion]:
    """Fases 4 y 5, con reintentos.

    Si tras agotar los reintentos sigue habiendo problemas, se devuelve el
    mejor intento (el que menos problemas dejó) con la advertencia en los
    logs. Devolverle un error al usuario cuando tenemos un CV casi correcto
    sería peor: el CV se descarga igual y los logs quedan para revisar.
    """
    cfg = get_settings()
    feedback_validador = ""
    mejor: tuple[CVGenerado, ResultadoValidacion] | None = None

    for intento in range(1, cfg.max_reintentos_generacion + 2):
        generado = await generacion.ejecutar(
            cv, jd, resultado_matching,
            log=log, feedback_validador=feedback_validador, intento=intento,
        )
        resultado = await validacion.validar(generado, cv, log=log, intento=intento)

        if resultado.aprobado:
            log.fase(5, "validación aprobada", intento=intento)
            return generado, resultado

        problemas = len(resultado.resumen_problemas())
        if mejor is None or problemas < len(mejor[1].resumen_problemas()):
            mejor = (generado, resultado)

        if intento <= cfg.max_reintentos_generacion:
            log.fase(
                5,
                "validación rechazada, se reintenta la generación",
                intento=intento,
                problemas=problemas,
            )
            feedback_validador = resultado.feedback_para_reintento
        else:
            log.fase_error(
                5,
                "SE AGOTARON LOS REINTENTOS: se devuelve el mejor intento",
                problemas=len(mejor[1].resumen_problemas()),
                detalle=" ; ".join(mejor[1].resumen_problemas()[:5]),
            )

    assert mejor is not None
    return mejor


async def generar(
    cv: CVExtraido,
    jd: OportunidadExtraida,
    resultado_matching: ResultadoMatching,
    *,
    log: LoggerCorrida,
    ep_nombre: str = "",
    reviewer: str = "",
    nombre_oportunidad: str = "",
) -> tuple[bytes, str, list[str], PaqueteFeedback, str, ResultadoValidacion]:
    """Fases 4-7."""
    # El feedback (Fase 6) solo depende del matching, así que puede correr en
    # paralelo con la generación+validación del CV, que es lo lento.
    tarea_cv = generar_cv_validado(cv, jd, resultado_matching, log=log)
    tarea_feedback = feedback.ejecutar(
        jd, resultado_matching, log=log,
        ep_nombre=ep_nombre, reviewer=reviewer,
        nombre_oportunidad=nombre_oportunidad,
    )
    (generado, resultado_validacion), (paquete, cuerpo_correo) = await asyncio.gather(
        tarea_cv, tarea_feedback
    )

    datos, nombre_archivo, faltantes = render.ejecutar(
        generado, log=log, puesto=jd.titulo_puesto
    )
    return (
        datos, nombre_archivo, faltantes, paquete, cuerpo_correo,
        resultado_validacion,
    )
