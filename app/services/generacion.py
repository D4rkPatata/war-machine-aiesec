"""Fase 4 — generación del CV adaptado, con grounding.

Además del prompt, hay una defensa en código: `_forzar_campos_literales`
sobreescribe con los datos del CV fuente todo lo que el modelo no tenía
permitido tocar. Aunque el LLM ignore la instrucción y "mejore" un nombre de
empresa o una fecha, el cambio no sobrevive a esta función.

Es más barato prevenir acá que detectar en la Fase 5 y pagar un reintento.
"""

from __future__ import annotations

import re

from ..lexico import cobertura, tokens
from ..logging_conf import LoggerCorrida
from ..prompts import generacion as p
from ..schemas.cv import CVExtraido
from ..schemas.generacion import (
    CVGenerado,
    ExperienciaGenerada,
    LogroReescrito,
)
from ..schemas.matching import ResultadoMatching
from ..schemas.oportunidad import OportunidadExtraida
from . import gemini


def _clave(texto: str) -> str:
    """Normaliza un texto para compararlo como referencia."""
    return re.sub(r"\s+", " ", (texto or "").strip().lower())


def _emparejar_experiencia(
    generada: ExperienciaGenerada, cv: CVExtraido, usadas: set[int]
) -> int | None:
    """Encuentra la experiencia original de la que salió ésta.

    Empareja por nombre de empresa, no por posición: el orden es justo lo que
    esta fase cambia. Si el nombre no coincide exacto, cae a una coincidencia
    por inclusión, que cubre el caso de que el modelo recorte un sufijo
    ("Nestlé Central America" vs "Nestlé").
    """
    objetivo = _clave(generada.source_empresa) or _clave(generada.empresa)
    if not objetivo:
        return None

    for i, origen in enumerate(cv.experiencia_laboral):
        if i not in usadas and _clave(origen.empresa) == objetivo:
            return i
    for i, origen in enumerate(cv.experiencia_laboral):
        if i in usadas:
            continue
        actual = _clave(origen.empresa)
        if actual and (actual in objetivo or objetivo in actual):
            return i
    return None


def _reubicar_logros(generado: CVGenerado, cv: CVExtraido) -> int:
    """Devuelve cada logro a la experiencia de la que realmente salió.

    Es la defensa contra el modo de falla más grave de esta fase: al
    reordenar experiencias, el modelo puede dejar un logro colgando de la
    empresa equivocada. Eso no es un error de estilo — le atribuye a un
    empleador un resultado que ocurrió en otro, y el CV pasa a afirmar algo
    que el original no dice.

    Se resuelve buscando el `source_texto` de cada logro entre los logros
    reales de cada experiencia del CV fuente. Un logro cuyo origen no existe
    en ninguna parte se descarta: es texto sin respaldo.
    """
    # texto original normalizado -> empresa a la que pertenece
    dueno: dict[str, str] = {}
    for origen in cv.experiencia_laboral:
        for logro in origen.logros:
            dueno[_clave(logro)] = _clave(origen.empresa)

    def buscar_dueno(source_texto: str) -> str | None:
        """Exacto primero; si no, el original más parecido.

        Sin el fallback difuso, que el modelo copie la referencia con una coma
        de más borraría TODOS los logros de la persona. Descartar es la
        respuesta correcta para texto inventado, no para una cita imperfecta.
        """
        clave = _clave(source_texto)
        if not clave:
            return None
        if clave in dueno:
            return dueno[clave]

        objetivo = tokens(source_texto)
        mejor, mejor_score = None, 0.0
        for original, empresa in dueno.items():
            score = cobertura(objetivo, original)
            if score > mejor_score:
                mejor, mejor_score = empresa, score
        return mejor if mejor_score >= 0.6 else None

    movidos = 0
    por_empresa: dict[str, list] = {}
    huerfanos: list = []

    for x in generado.experiencia_laboral:
        for logro in x.logros:
            propietario = buscar_dueno(logro.source_texto)
            if propietario is None:
                huerfanos.append(logro)
            else:
                por_empresa.setdefault(propietario, []).append(logro)
                if propietario != _clave(x.empresa):
                    movidos += 1

    for x in generado.experiencia_laboral:
        x.logros = por_empresa.get(_clave(x.empresa), [])

    return movidos + len(huerfanos)


def _forzar_campos_literales(
    generado: CVGenerado, cv: CVExtraido, log: LoggerCorrida
) -> CVGenerado:
    """Restaura desde el CV fuente todo lo que el LLM no debía reescribir.

    El modelo solo tiene licencia sobre `resumen_perfil`, `descripcion` y el
    texto de los `logros`. Todo lo demás se pisa con el original.
    """
    generado.datos_contacto = cv.datos_contacto.model_copy(deep=True)
    generado.educacion = [e.model_copy(deep=True) for e in cv.educacion]
    generado.voluntariados = [v.model_copy(deep=True) for v in cv.voluntariados]
    generado.idiomas = [i.model_copy(deep=True) for i in cv.idiomas]

    # Conocimientos: se acepta el reorden, pero el conjunto tiene que ser el
    # mismo. Se reconstruye a partir del original para descartar agregados y
    # recuperar los que se hayan perdido en el camino.
    originales = list(cv.conocimientos)
    vistos: list[str] = []
    for c in generado.conocimientos:
        if c in originales and c not in vistos:
            vistos.append(c)
    vistos += [c for c in originales if c not in vistos]
    generado.conocimientos = vistos

    # Empresa, cargo y fechas se reponen desde el CV fuente, emparejando por
    # nombre de empresa en vez de por posición.
    limpias: list[ExperienciaGenerada] = []
    usadas: set[int] = set()
    sin_emparejar = 0

    for x in generado.experiencia_laboral:
        i = _emparejar_experiencia(x, cv, usadas)
        if i is None:
            # No se pudo trazar a ninguna experiencia real: se descarta. La
            # Fase 5 lo habría rechazado igual, y dejarlo pasar significaría
            # publicar un empleo que el CV original no tiene.
            sin_emparejar += 1
            continue
        usadas.add(i)
        origen = cv.experiencia_laboral[i]
        x.source_empresa = origen.empresa
        x.empresa = origen.empresa
        x.cargo = origen.cargo
        x.fecha_inicio = origen.fecha_inicio
        x.fecha_fin = origen.fecha_fin
        x.source_descripcion = origen.descripcion
        limpias.append(x)

    generado.experiencia_laboral = limpias
    reubicados = _reubicar_logros(generado, cv)

    # Si el modelo omitió experiencias enteras, se reponen al final con su
    # texto original: quitarle trabajos al CV de alguien no es una decisión
    # que le toque al sistema.
    for i, origen in enumerate(cv.experiencia_laboral):
        if i in usadas:
            continue
        generado.experiencia_laboral.append(
            ExperienciaGenerada(
                source_empresa=origen.empresa,
                empresa=origen.empresa,
                cargo=origen.cargo,
                fecha_inicio=origen.fecha_inicio,
                fecha_fin=origen.fecha_fin,
                descripcion=origen.descripcion,
                source_descripcion=origen.descripcion,
                logros=[
                    LogroReescrito(texto=l, source_texto=l) for l in origen.logros
                ],
            )
        )

    if sin_emparejar or reubicados:
        log.fase_error(
            4,
            "se corrigieron atribuciones del CV generado",
            experiencias_descartadas=sin_emparejar,
            logros_reubicados=reubicados,
        )
    return generado


async def ejecutar(
    cv: CVExtraido,
    jd: OportunidadExtraida,
    matching: ResultadoMatching,
    *,
    log: LoggerCorrida,
    feedback_validador: str = "",
    intento: int = 1,
) -> CVGenerado:
    generado = await gemini.generar_json(
        schema=CVGenerado,
        system=p.SYSTEM,
        partes=[p.prompt(cv, jd, matching, feedback_validador)],
        log=log,
        etiqueta=f"4-generacion(i{intento})",
        # Baja, pero no 0: reescribir con vocabulario del puesto necesita algo
        # de margen. Los datos duros los blinda el código, no la temperatura.
        temperatura=0.3,
    )

    generado = _forzar_campos_literales(generado, cv, log)

    logros_fuente = sum(len(x.logros) for x in cv.experiencia_laboral)
    logros_salida = sum(len(x.logros) for x in generado.experiencia_laboral)
    log.fase(
        4,
        "CV adaptado generado",
        intento=intento,
        experiencias=len(generado.experiencia_laboral),
        # Los dos juntos: `logros=0` a secas no distingue "el CV no tenía
        # logros" de "los descartamos todos", que son problemas opuestos.
        logros=f"{logros_salida}/{logros_fuente}",
        con_feedback="sí" if feedback_validador else "no",
    )
    if logros_fuente == 0:
        log.fase(
            4,
            "el CV fuente no tiene logros en ninguna experiencia: el CV de "
            "salida va a quedar sin bullets",
        )
    return generado
