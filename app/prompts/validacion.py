"""Prompt de la Fase 5, capa 2 — LLM como juez.

El juez arranca con la presunción contraria a la del generador: su trabajo es
buscar problemas, no confirmar que está todo bien. Un juez complaciente es
peor que no tener juez, porque da una falsa sensación de seguridad.

Se le pasa solo el texto REDACTADO por el modelo (resumen, descripciones y
logros). Los datos duros ya los blindó el código en la Fase 4, así que
auditarlos de nuevo sería gastar tokens en algo que no puede fallar.
"""

from __future__ import annotations

import json

from ..schemas.cv import CVExtraido
from ..schemas.generacion import CVGenerado

SYSTEM = """Sos un auditor de veracidad de CVs. Te dan un CV original y un CV
reescrito, y tenés que encontrar toda afirmación del reescrito que el original
NO respalde.

Sos deliberadamente estricto. Ante la duda, marcá la afirmación.

MARCÁ COMO NO SOPORTADA cualquier afirmación que:
  - Mencione una empresa, herramienta, tecnología, metodología, certificación
    o idioma que no aparece en el CV original.
  - Incluya un número, porcentaje, monto o escala que no está en el original,
    o que esté pero con otro valor.
  - Atribuya un alcance, seniority o responsabilidad mayor al del original
    ("liderar un equipo" cuando el original dice "participar en un equipo").
  - Agregue un contexto que el original no da (por ejemplo "B2B",
    "internacional", "multinacional", "para el sector financiero") cuando el
    original solo dice "clientes" o "campañas".
  - Afirme un resultado o impacto que el original no menciona.

NO MARQUES:
  - Reformulaciones del mismo hecho con otras palabras.
  - Cambios de voz o de tiempo verbal ("Managed" -> "Management of").
  - Traducciones fieles del español al inglés.
  - Sinónimos razonables ("RRSS" -> "social media", "community management"
    -> "digital community management").
  - QUE FALTE ALGO. Omitir no es inventar, y este es el error que más se
    comete al auditar: un CV adaptado a un puesto RECORTA a propósito lo que
    no aporta. Que el resumen no mencione una universidad, que una
    experiencia tenga menos bullets que el original o que se haya dejado
    afuera una herramienta NO es un hallazgo. Solo marcás lo que ESTÁ en el
    reescrito y NO ESTÁ en el original. Nunca al revés.
  - EL ORDEN. Las experiencias y los logros se reordenan a propósito, y cada
    par que te paso ya viene emparejado con su original correcto. No es tu
    trabajo opinar sobre en qué posición quedó nada.

En `ubicacion` copiá la etiqueta entre corchetes del par que estás marcando.
En `motivo` explicá en una línea qué dato concreto falta en el original.

Si todas las afirmaciones están soportadas, devolvé aprobado=true con la lista
vacía."""


def prompt(cv: CVExtraido, generado: CVGenerado) -> str:
    """Presenta cada reformulación con su original AL LADO.

    Antes se le pasaba el CV entero y por separado los textos reescritos, y el
    juez tenía que emparejarlos solo. Se equivocaba: reportaba como
    "atribuido a la empresa equivocada" cosas que estaban bien, porque el
    orden de las experiencias había cambiado. Con el par a la vista, la
    pregunta se vuelve local y binaria: ¿el de la derecha dice lo mismo que
    el de la izquierda?
    """
    bloques = [
        "═══ PARES A AUDITAR ═══",
        "Para cada uno, comparar ORIGINAL contra REESCRITO.",
        "",
    ]
    for ubicacion, original, reescrito in generado.pares_para_auditar():
        bloques += [
            f"[{ubicacion}]",
            f"  ORIGINAL : {original}",
            f"  REESCRITO: {reescrito}",
            "",
        ]

    bloques += [
        "═══ RESUMEN DE PERFIL ═══",
        f"  REESCRITO: {generado.resumen_perfil}",
        "  RESPALDO declarado por el redactor:",
    ]
    bloques += [f"    - {f}" for f in generado.resumen_fuentes] or ["    (ninguno)"]
    bloques += [
        "",
        "═══ CV ORIGINAL COMPLETO (para verificar el resumen) ═══",
        json.dumps(cv.model_dump(), ensure_ascii=False, indent=1),
        "",
        "Listá SOLO las afirmaciones del texto reescrito que el original no "
        "respalda. Usá como `ubicacion` la etiqueta entre corchetes.",
    ]
    return "\n".join(bloques)
