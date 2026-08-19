"""Fase 3 (parte a) — motor de matching, sin LLM.

════ POR QUÉ LOS EMBEDDINGS NO DECIDEN ACÁ ════

El diseño original iba a clasificar por similitud de embeddings. Se midió
contra un caso real (CV de marketing vs oportunidad de marketing) y no
funciona:

  SEMANTIC_SIMILARITY      matches reales desde 0.863, falsos hasta 0.842
                           -> separación +0.020
  RETRIEVAL_QUERY/DOCUMENT matches reales desde 0.684, falsos hasta 0.686
                           -> separación -0.002 (los falsos puntúan MÁS alto)

Ejemplos concretos del fracaso: "Conocimiento de Power BI" contra "Excel
intermedio" da 0.842, y "campañas B2B" contra un resumen genérico da 0.822 —
por encima de varios matches legítimos.

La causa es estructural, no un problema de umbral: todo el texto de un CV de
marketing y todos los requisitos de un puesto de marketing caen en la misma
vecindad semántica. El coseno responde "¿esto habla de marketing?", que no es
la pregunta. La pregunta es "¿esta persona sabe esta herramienta concreta?",
y ahí lo que discrimina es el término literal.

════ QUÉ SE HACE EN CAMBIO ════

1. DECIDE la cobertura léxica con stemming: qué proporción de las raíces del
   requisito aparece en el CV. "Power BI" no está -> gap, sin ambigüedad.
2. Los embeddings RESCATAN paráfrasis que lo léxico no ve ("Mailchimp" cubre
   "herramientas de email marketing"). Solo pueden promover un gap a
   match_parcial, nunca a match_directo, y solo si el coseno se despega
   fuerte de la distribución de esa corrida.
3. Los embeddings RANKEAN qué evidencia mostrar, que es donde sí son buenos.

El rescate usa un umbral RELATIVO (z sobre la mediana y el p90 de todos los
pares de la corrida), no absoluto: la escala del coseno cambia según el
modelo y el dominio, la posición dentro de la distribución no.
"""

from __future__ import annotations

import re
import statistics

from ..config import get_settings
from ..lexico import cobertura_ponderada, idf, tokens
from ..logging_conf import LoggerCorrida
from ..schemas.cv import CVExtraido
from ..schemas.matching import Evidencia, ResultadoMatching, ResultadoRequisito
from ..schemas.oportunidad import OportunidadExtraida
from . import gemini, rubrica

TOP_EVIDENCIAS = 3

# "1 to 3 years of experience", "mínimo 2 años", "at least 18 months".
# Se captura el primer número, que es el mínimo pedido.
_RE_DURACION = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(?:\+|-|–|to|a|or more|y mas|y más)?\s*"
    r"(?:\d+(?:[.,]\d+)?)?\s*(years?|años?|anios?|meses|months?)",
    re.IGNORECASE,
)


def _meses_requeridos(texto: str) -> int | None:
    """Meses mínimos que pide un requisito de duración, o None si no lo es.

    Un requisito como "1 to 3 years of experience" no se puede resolver
    comparando texto: tokeniza a {1, 3}, que no significa nada. La duración
    de la experiencia es un cálculo sobre las fechas del CV, no una palabra
    que esté o no esté escrita en él.
    """
    m = _RE_DURACION.search(texto)
    if not m:
        return None
    cantidad = float(m.group(1).replace(",", "."))
    unidad = m.group(2).lower()
    return round(cantidad * (1 if unidad.startswith(("mes", "month")) else 12))


def _normalizar_z(cos: float, mediana: float, p90: float) -> float:
    """Cuántos "anchos de distribución" por encima de la mediana está el
    coseno. Independiente de la escala absoluta del modelo."""
    ancho = p90 - mediana
    if ancho <= 1e-6:
        return 0.0
    return (cos - mediana) / ancho


def _clasificar(lex: float, z: float) -> str:
    cfg = get_settings()
    if lex >= cfg.umbral_lexico_directo:
        return "match_directo"
    if lex >= cfg.umbral_lexico_parcial:
        return "match_parcial"
    # Rescate semántico: solo hasta parcial, y solo si se despega de verdad.
    if z >= cfg.umbral_rescate_z:
        return "match_parcial"
    return "gap"


async def ejecutar(
    cv: CVExtraido, jd: OportunidadExtraida, *, log: LoggerCorrida
) -> ResultadoMatching:
    evidencias = cv.texto_por_ruta()
    items = jd.items_a_evaluar()

    if not evidencias or not items:
        log.fase(3, "sin material para matchear", evidencias=len(evidencias),
                 requisitos=len(items))
        return ResultadoMatching(senales=rubrica.evaluar(cv, jd, []))

    rutas = list(evidencias.keys())
    textos_ev = [evidencias[r] for r in rutas]
    textos_req = [t for t, _ in items]

    # Una sola llamada de embeddings para todo, con cuota independiente de la
    # de generación.
    vectores = await gemini.embeddings(textos_req + textos_ev, log=log)
    vec_req = vectores[: len(textos_req)]
    vec_ev = vectores[len(textos_req) :]

    # Matriz completa de cosenos: hace falta entera para poder calcular la
    # distribución de la corrida antes de clasificar nada.
    matriz = [[gemini.coseno(vr, ve) for ve in vec_ev] for vr in vec_req]
    todos = [c for fila in matriz for c in fila]
    mediana = statistics.median(todos)
    ordenados = sorted(todos)
    p90 = ordenados[min(int(len(ordenados) * 0.9), len(ordenados) - 1)]

    # Pesos por rareza sobre el corpus de esta corrida: "B2B" tiene que pesar
    # mucho más que "campañas" dentro del requisito "campañas B2B".
    pesos = idf(textos_ev + textos_req)

    meses_cv, _ = rubrica.meses_experiencia(cv)

    resultados: list[ResultadoRequisito] = []
    puntaje_ruta: dict[str, float] = {}
    rescatados = 0
    por_duracion = 0

    for (texto_req, tipo), fila in zip(items, matriz):
        toks = tokens(texto_req)

        candidatos: list[tuple[float, float, float, str]] = []
        for ruta, cos in zip(rutas, fila):
            lex = cobertura_ponderada(toks, evidencias[ruta], pesos)
            # Para rankear evidencia vale el máximo: si una coincide
            # literalmente es la mejor prueba, aunque el coseno no lo note.
            candidatos.append((max(cos, lex), lex, cos, ruta))

        candidatos.sort(reverse=True)
        mejores = candidatos[:TOP_EVIDENCIAS]

        mejor_lex = max((l for _, l, _, _ in candidatos), default=0.0)
        mejor_cos = max((c for _, _, c, _ in candidatos), default=0.0)
        z = _normalizar_z(mejor_cos, mediana, p90)

        estado = _clasificar(mejor_lex, z)
        if estado == "match_parcial" and mejor_lex < get_settings().umbral_lexico_parcial:
            rescatados += 1

        # Los requisitos de duración se resuelven con las fechas del CV, no
        # con la comparación de texto, que para ellos no significa nada.
        requeridos = _meses_requeridos(texto_req)
        if requeridos:
            por_duracion += 1
            if meses_cv >= requeridos:
                estado = "match_directo"
            elif meses_cv >= requeridos * 0.6:
                estado = "match_parcial"
            else:
                estado = "gap"

        resultados.append(
            ResultadoRequisito(
                requisito=texto_req,
                tipo=tipo,  # type: ignore[arg-type]
                estado=estado,  # type: ignore[arg-type]
                evidencias=[
                    Evidencia(ruta=r, texto=evidencias[r][:300], score=round(comb, 4))
                    for comb, _, _, r in mejores
                    if estado != "gap"
                ],
            )
        )

        if estado != "gap":
            peso = 2.0 if tipo == "obligatorio" else 1.0
            for comb, _, _, r in mejores:
                puntaje_ruta[r] = puntaje_ruta.get(r, 0.0) + comb * peso

    prioritarias = [r for r, _ in sorted(puntaje_ruta.items(), key=lambda kv: -kv[1])][
        :15
    ]
    senales = rubrica.evaluar(cv, jd, resultados)

    conteo = {"match_directo": 0, "match_parcial": 0, "gap": 0}
    for r in resultados:
        conteo[r.estado] += 1
    log.fase(
        3,
        "matching listo",
        requisitos=len(resultados),
        directos=conteo["match_directo"],
        parciales=conteo["match_parcial"],
        gaps=conteo["gap"],
        rescates_semanticos=rescatados,
        por_duracion=por_duracion,
        meses_cv=meses_cv,
        cos_mediana=round(mediana, 3),
        cos_p90=round(p90, 3),
        a_preguntar=sum(1 for s in senales if s.vale_preguntar),
    )

    return ResultadoMatching(
        requisitos=resultados, senales=senales, rutas_prioritarias=prioritarias
    )
