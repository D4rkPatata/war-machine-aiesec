"""Fase 6 — preguntas de mejora y correo, en una sola llamada.

Además del prompt, hay una red de seguridad en código: `_sanear` borra
cualquier frase que se le escape al modelo con puntajes, porcentajes o
referencias al marco de evaluación interno. El prompt lo prohíbe, pero
"prohibido en el prompt" no es una garantía; esto sí.
"""

from __future__ import annotations

import re

from ..logging_conf import LoggerCorrida
from ..prompts import feedback as p
from ..schemas.feedback import PaqueteFeedback
from ..schemas.matching import ResultadoMatching
from ..schemas.oportunidad import OportunidadExtraida
from . import gemini

MAX_SUGERENCIAS = 8

# El modelo mete el saludo dentro del párrafo aunque el prompt se lo prohíba,
# y como `armar_correo` agrega el suyo, el correo salía con "Hola Daniel,"
# dos veces seguidas. Una instrucción en el prompt no es una garantía; esto sí.
_RE_SALUDO = re.compile(
    # El \b evita que «Holanda es un país.» se lea como el saludo «Hola».
    r"^\s*(hola|estimad[oa]|buenos d[ií]as|buenas tardes|querid[oa])\b"
    # El nombre del saludo no puede contener puntuación: sin excluir "," y ":"
    # del medio, en «Estimada María: revisé tu CV y me parece sólido.» el
    # cuantificador se comía la frase entera hasta el punto final.
    r"[^.!?,:\n]{0,40}[,.:!]\s*",
    re.IGNORECASE,
)
# Lo mismo con la firma, que el sistema también agrega aparte.
_RE_FIRMA = re.compile(
    r"\s*(saludos( cordiales)?|un abrazo|atentamente|quedo atent[oa])\s*[,.]?\s*$",
    re.IGNORECASE,
)


def _sin_saludo_ni_firma(texto: str) -> str:
    """Saca el saludo y la firma que el modelo agrega de más."""
    t = _RE_SALUDO.sub("", texto.strip())
    t = _RE_FIRMA.sub("", t).strip()
    # Si sacar el saludo dejó la frase empezando en minúscula, se corrige.
    return t[:1].upper() + t[1:] if t else t

# Cualquier rastro del sistema de evaluación interno.
_PROHIBIDO = re.compile(
    r"(\d+\s*%|\bpuntaj\w*|\bpuntúa\w*|\bpuntua\w*|\bpunto[s]?\s+(de|en|sobre)\b"
    r"|\brúbrica\w*|\brubrica\w*|\bponderaci\w*|\bpeso[s]?\s+(de|en|del)\b"
    r"|\bmarco\s+de\s+evaluaci\w*|\bescala\s+de\s+evaluaci\w*"
    r"|\bcalificaci\w*|\bscore\b|\bnota\s+(de|en)\b)",
    re.IGNORECASE,
)


def _limpiar_markdown(texto: str) -> str:
    """El correo se envía como texto plano; el Markdown se ve horrible ahí."""
    texto = re.sub(r"\*\*(.+?)\*\*", r"\1", texto)
    texto = re.sub(r"__(.+?)__", r"\1", texto)
    texto = re.sub(r"(?m)^(\s*)[\*\-\+]\s+", r"\1• ", texto)
    texto = re.sub(r"\*(.+?)\*", r"\1", texto)
    texto = re.sub(r"(?m)^#{1,6}\s+", "", texto)
    return texto.strip()


def armar_correo(
    paquete: PaqueteFeedback, ep_nombre: str, reviewer: str
) -> str:
    """Arma el cuerpo del correo en código, no en el modelo.

    Antes se le pedía el cuerpo entero y volvía en un solo bloque sin saltos
    de línea, con las preguntas reescritas y con peor ortografía que las de
    `sugerencias`. Armándolo acá, el correo y la lista de sugerencias no
    pueden divergir, los saltos están garantizados y el modelo solo aporta
    los tres párrafos de prosa.
    """
    primer_nombre = (ep_nombre or "").strip().split(" ")[0]
    saludo = f"Hola {primer_nombre}," if primer_nombre else "Hola,"

    bloques = [saludo, paquete.correo_reconocimiento.strip()]

    if paquete.sugerencias:
        if paquete.correo_introduccion.strip():
            bloques.append(paquete.correo_introduccion.strip())
        bloques.append(
            "\n".join(f"• {s.texto.strip()}" for s in paquete.sugerencias)
        )

    if paquete.correo_cierre.strip():
        bloques.append(paquete.correo_cierre.strip())

    firma = f"{reviewer} - Talent Development" if reviewer else "Talent Development"
    bloques.append(f"Saludos,\n{firma}")

    return "\n\n".join(b for b in bloques if b)


def _sanear(paquete: PaqueteFeedback, *, log: LoggerCorrida) -> PaqueteFeedback:
    """Elimina todo rastro de la rúbrica interna.

    En las sugerencias se descarta la entrada completa: una sugerencia
    mutilada a mitad de frase es peor que una sugerencia menos. En el correo
    se borra solo la línea infractora, para no romper el resto del texto.
    """
    limpias = []
    descartadas = 0
    for s in paquete.sugerencias:
        if _PROHIBIDO.search(s.texto):
            descartadas += 1
            continue
        limpias.append(s)
    paquete.sugerencias = limpias[:MAX_SUGERENCIAS]

    parrafos_fuera = 0
    for campo in ("correo_reconocimiento", "correo_introduccion", "correo_cierre"):
        texto = _sin_saludo_ni_firma(_limpiar_markdown(getattr(paquete, campo)))
        if _PROHIBIDO.search(texto):
            parrafos_fuera += 1
            texto = ""
        setattr(paquete, campo, texto)

    if _PROHIBIDO.search(paquete.asunto_correo):
        paquete.asunto_correo = "Feedback de tu CV"

    if descartadas or parrafos_fuera:
        log.fase_error(
            6,
            "se filtró lenguaje de la rúbrica interna y fue removido",
            sugerencias=descartadas,
            parrafos_correo=parrafos_fuera,
        )
    return paquete


async def ejecutar(
    jd: OportunidadExtraida,
    matching: ResultadoMatching,
    *,
    log: LoggerCorrida,
    ep_nombre: str = "",
    reviewer: str = "",
    nombre_oportunidad: str = "",
) -> tuple[PaqueteFeedback, str]:
    """Devuelve (paquete del modelo, cuerpo del correo ya armado)."""
    paquete = await gemini.generar_json(
        schema=PaqueteFeedback,
        system=p.SYSTEM,
        partes=[p.prompt(jd, matching, ep_nombre, reviewer, nombre_oportunidad)],
        log=log,
        etiqueta="6-feedback",
        # Es la única fase donde queremos que suene humano.
        temperatura=0.6,
    )
    paquete = _sanear(paquete, log=log)
    cuerpo = armar_correo(paquete, ep_nombre, reviewer)

    log.fase(
        6,
        "feedback generado",
        sugerencias=len(paquete.sugerencias),
        preguntas=sum(1 for s in paquete.sugerencias if s.tipo == "pregunta"),
        palabras_correo=len(cuerpo.split()),
    )
    return paquete, cuerpo
