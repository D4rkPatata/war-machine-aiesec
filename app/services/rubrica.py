"""Fase 3 (parte b) — señales de la rúbrica, determinísticas y sin LLM.

Cómo se usa el Marco de Evaluación 25.26 acá:

  NO se clasifica ni se puntúa el CV con él. No hay pesos ni puntajes en este
  archivo ni en ningún otro del proyecto.

  SÍ se usa como checklist blando: por cada categoría se responde "¿esto está,
  está a medias, o no está?" y "¿vale la pena preguntarle al candidato por
  esto?". Ese booleano es lo único que consume la Fase 6.

Los cortes de la rúbrica (tramos de experiencia, escala CEFR, licenciatura vs
carrera inconclusa) se usan solo para decidir DÓNDE mirar, no para asignar
valor a nada.
"""

from __future__ import annotations

import unicodedata

from ..fechas import meses_entre
from ..schemas.cv import CVExtraido
from ..schemas.matching import ResultadoRequisito, SenalRubrica
from ..schemas.oportunidad import OportunidadExtraida
from ..vocabularios import (
    PALABRAS_EN_CURSO,
    PALABRAS_TITULO_COMPLETO,
    TRAMOS_EXPERIENCIA_MESES,
)


def normalizar(texto: str) -> str:
    """minúsculas sin tildes, para comparar sin sorpresas."""
    sin_tildes = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in sin_tildes if not unicodedata.combining(c))


# ── categorías ───────────────────────────────────────────────────────────────


def _ingles(cv: CVExtraido, jd: OportunidadExtraida) -> SenalRubrica:
    lo_pide = bool(jd.nivel_ingles_requerido)
    # El CV puede venir en cualquiera de los dos idiomas, y tras la Fase 2c
    # llega traducido: hay que reconocer las dos formas.
    entrada = next(
        (
            i
            for i in cv.idiomas
            if any(clave in normalizar(i.idioma) for clave in ("ingl", "english"))
        ),
        None,
    )

    if entrada is None:
        return SenalRubrica(
            categoria="nivel_ingles",
            estado="ausente",
            detalle=(
                "El CV no menciona inglés."
                + (f" La oportunidad pide: {jd.nivel_ingles_requerido}."
                   if lo_pide else "")
            ),
            vale_preguntar=True,
        )
    if entrada.nivel_cefr is None:
        return SenalRubrica(
            categoria="nivel_ingles",
            estado="parcial",
            detalle=(
                f"Menciona inglés como «{entrada.nivel}» pero sin nivel MCER "
                "explícito (A1-C2) ni certificación."
            ),
            vale_preguntar=True,
        )
    return SenalRubrica(
        categoria="nivel_ingles",
        estado="presente",
        detalle=f"Nivel de inglés declarado con código explícito: {entrada.nivel_cefr}.",
        vale_preguntar=False,
    )


def meses_experiencia(cv: CVExtraido) -> tuple[int, int]:
    """(meses acumulados, experiencias sin fechas legibles).

    La usa también la Fase 3: un requisito como "1 to 3 years of experience"
    no se puede resolver comparando texto — es un cálculo sobre fechas.
    """
    meses = 0
    sin_fechas = 0
    for x in cv.experiencia_laboral:
        m = meses_entre(x.fecha_inicio, x.fecha_fin)
        if m is None:
            sin_fechas += 1
        else:
            meses += m
    return meses, sin_fechas


def _experiencia(cv: CVExtraido) -> SenalRubrica:
    if not cv.experiencia_laboral:
        return SenalRubrica(
            categoria="experiencia_profesional",
            estado="ausente",
            detalle="El CV no registra experiencia laboral.",
            vale_preguntar=True,
        )

    meses_total, sin_fechas = meses_experiencia(cv)

    if sin_fechas:
        return SenalRubrica(
            categoria="experiencia_profesional",
            estado="parcial",
            detalle=(
                f"{sin_fechas} de {len(cv.experiencia_laboral)} experiencias no "
                "tienen fechas legibles, así que no se puede dimensionar el "
                "tiempo total."
            ),
            vale_preguntar=True,
        )

    minimo = TRAMOS_EXPERIENCIA_MESES[0]
    if meses_total < minimo:
        return SenalRubrica(
            categoria="experiencia_profesional",
            estado="parcial",
            detalle=f"Experiencia acumulada visible: ~{meses_total} meses.",
            vale_preguntar=True,
        )
    return SenalRubrica(
        categoria="experiencia_profesional",
        estado="presente",
        detalle=f"Experiencia acumulada visible: ~{meses_total} meses.",
        vale_preguntar=False,
    )


def _educacion(cv: CVExtraido) -> SenalRubrica:
    formales = [e for e in cv.educacion if e.tipo in ("pregrado", "posgrado")]
    if not formales:
        return SenalRubrica(
            categoria="educacion",
            estado="ausente",
            detalle="No hay estudios de pregrado ni posgrado en el CV.",
            vale_preguntar=True,
        )

    for e in formales:
        texto = normalizar(f"{e.titulo} {e.fecha_fin or ''}")
        completo = any(p in texto for p in PALABRAS_TITULO_COMPLETO)
        en_curso = any(p in texto for p in PALABRAS_EN_CURSO)
        if completo and not en_curso:
            return SenalRubrica(
                categoria="educacion",
                estado="presente",
                detalle=f"Título completo declarado: {e.titulo}.",
                vale_preguntar=False,
            )

    return SenalRubrica(
        categoria="educacion",
        estado="parcial",
        detalle=(
            "Hay estudios superiores, pero no queda claro si la carrera está "
            "concluida ni cuál es el grado obtenido."
        ),
        vale_preguntar=True,
    )


def _cursos(cv: CVExtraido) -> SenalRubrica:
    cursos = [e for e in cv.educacion if e.tipo == "curso"]
    if cursos:
        return SenalRubrica(
            categoria="cursos_extra",
            estado="presente",
            detalle=f"{len(cursos)} curso(s) o certificación(es) en el CV.",
            vale_preguntar=False,
        )
    return SenalRubrica(
        categoria="cursos_extra",
        estado="ausente",
        detalle="No hay cursos ni certificaciones adicionales.",
        vale_preguntar=True,
    )


def _aiesecer(cv: CVExtraido) -> SenalRubrica:
    roles = cv.perfil_aiesecer.roles_detectados
    if roles:
        return SenalRubrica(
            categoria="perfil_aiesecer",
            estado="presente",
            detalle=f"Roles de AIESEC detectados: {', '.join(roles)}.",
            vale_preguntar=False,
        )
    return SenalRubrica(
        categoria="perfil_aiesecer",
        estado="ausente",
        detalle="El CV no menciona ningún rol dentro de AIESEC.",
        vale_preguntar=True,
    )


def _voluntariado(cv: CVExtraido) -> SenalRubrica:
    if cv.voluntariados:
        return SenalRubrica(
            categoria="voluntariado",
            estado="presente",
            detalle=f"{len(cv.voluntariados)} voluntariado(s) en el CV.",
            vale_preguntar=False,
        )
    return SenalRubrica(
        categoria="voluntariado",
        estado="ausente",
        detalle="No hay voluntariados registrados.",
        vale_preguntar=True,
    )


def _emprendedor(cv: CVExtraido) -> SenalRubrica:
    if cv.perfil_emprendedor.tiene_experiencia:
        return SenalRubrica(
            categoria="perfil_emprendedor",
            estado="presente",
            detalle=cv.perfil_emprendedor.detalle or "Menciona haber emprendido.",
            vale_preguntar=False,
        )
    return SenalRubrica(
        categoria="perfil_emprendedor",
        estado="ausente",
        detalle="No se menciona experiencia emprendiendo o con negocio propio.",
        vale_preguntar=True,
    )


def _skills(
    cv: CVExtraido, requisitos: list[ResultadoRequisito], *, blandas: bool
) -> SenalRubrica:
    """Alineación de skills con la oportunidad.

    Se considera "alineada" una skill que efectivamente aparece como evidencia
    de algún requisito con match. Es más honesto que contar cuántas skills
    tiene el CV: lo que importa es si sirven PARA ESTE puesto.
    """
    categoria = "soft_skills" if blandas else "hard_skills"
    campo = "soft_skills_mencionadas" if blandas else "hard_skills_mencionadas"
    etiqueta = "blandas" if blandas else "técnicas"
    declaradas = getattr(cv, campo)

    if not declaradas:
        return SenalRubrica(
            categoria=categoria,
            estado="ausente",
            detalle=f"El CV no menciona habilidades {etiqueta}.",
            vale_preguntar=True,
        )

    usadas = {
        ev.ruta
        for r in requisitos
        if r.estado in ("match_directo", "match_parcial")
        for ev in r.evidencias
        if ev.ruta.startswith(f"{campo}[")
    }
    if usadas:
        return SenalRubrica(
            categoria=categoria,
            estado="presente",
            detalle=(
                f"{len(usadas)} de {len(declaradas)} habilidades {etiqueta} "
                "conectan con lo que pide la oportunidad."
            ),
            vale_preguntar=False,
        )
    return SenalRubrica(
        categoria=categoria,
        estado="parcial",
        detalle=(
            f"El CV declara {len(declaradas)} habilidades {etiqueta}, pero "
            "ninguna se alinea con lo que pide esta oportunidad."
        ),
        vale_preguntar=True,
    )


def evaluar(
    cv: CVExtraido,
    jd: OportunidadExtraida,
    requisitos: list[ResultadoRequisito],
) -> list[SenalRubrica]:
    """Las 9 categorías del Marco de Evaluación, como señales cualitativas."""
    return [
        _ingles(cv, jd),
        _experiencia(cv),
        _educacion(cv),
        _cursos(cv),
        _aiesecer(cv),
        _voluntariado(cv),
        _emprendedor(cv),
        _skills(cv, requisitos, blandas=True),
        _skills(cv, requisitos, blandas=False),
    ]
