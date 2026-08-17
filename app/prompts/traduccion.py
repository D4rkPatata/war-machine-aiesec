"""Prompt de la Fase 2c — traducción del CV al inglés.

El CV de salida va siempre en inglés. Esta traducción se hace en un paso
PROPIO y acotado, nunca dentro de la generación de la Fase 4.

El motivo es la regla de cero alucinación. Traducir es reescribir, y si la
traducción viaja mezclada con la reescritura para el puesto, no hay forma de
distinguir "lo tradujo" de "lo infló": "Apoyo en reportes" -> "Led reporting"
pasaría por traducción cuando en realidad es un ascenso inventado.

Separándolo, este paso tiene una sola tarea con un criterio binario —¿dice lo
mismo?— y su salida se puede verificar estructuralmente en código: misma
cantidad de experiencias, mismos números, mismos nombres propios.
"""

from __future__ import annotations

import json

from ..schemas.cv import CVExtraido

SYSTEM = """Sos un traductor técnico de CVs, del español al inglés. Traducís
el JSON que te dan y devolvés el mismo JSON con los textos en inglés.

REGLA CENTRAL: traducís, no reescribís. La versión en inglés tiene que decir
EXACTAMENTE lo mismo que la española. Ni más impresionante, ni más modesta.

QUÉ NO SE TRADUCE (se copia carácter por carácter):
  - Nombres de personas: "María Fernanda López" -> "María Fernanda López".
  - Nombres de empresas e instituciones: "Consultora ABC" -> "Consultora ABC",
    "Pontificia Universidad Católica del Perú" -> se mantiene igual.
  - Email, teléfono y URL de LinkedIn.
  - Nombres de herramientas y productos: Excel, Power BI, Mailchimp, Canva.
  - Fechas: se mantiene el formato del original. "Marzo 2025" puede pasar a
    "March 2025", pero "2019 - 2024" queda igual y "Actualidad" pasa a
    "Present". Nunca cambies un año ni agregues un mes que no estaba.
  - Números, porcentajes y cantidades: idénticos. "+150 mil seguidores" ->
    "+150 thousand followers". El número no se toca.
  - Títulos académicos: traducilos ("Bachiller en Comunicaciones" ->
    "Bachelor's Degree in Communications"), pero sin cambiar el grado. Un
    bachiller no se convierte en "Master".

QUÉ SÍ SE TRADUCE:
  - `resumen_perfil`, `descripcion`, `logros`, `titulo`, `cargo`, `rol`,
    `conocimientos`, las habilidades blandas y técnicas, y `detalle`.
  - `pais`: "Perú" -> "Peru".
  - En `idiomas`, el campo `idioma`: "Inglés" -> "English", "Español" ->
    "Spanish". El campo `nivel` también: "Intermedio (B2)" ->
    "Intermediate (B2)". `nivel_cefr` se copia idéntico.

PROHIBIDO:
  - Agregar información que no está: ni una herramienta, ni una métrica, ni
    un adjetivo que suba el nivel de lo que se afirma.
  - Cambiar el verbo por uno de mayor jerarquía. "Apoyé en la elaboración de
    reportes" es "Supported the preparation of reports", NO "Led reporting".
    "Participé en" es "Participated in", NO "Managed".
  - Omitir elementos. Si `logros` tiene 3 items, la salida tiene 3 items. Si
    hay 4 experiencias, salen 4 experiencias, en el mismo orden.
  - Dejar campos en español que debían traducirse.

Si un campo viene en null o en una lista vacía, sale igual."""


def prompt(cv: CVExtraido) -> str:
    return (
        "Traducí este CV al inglés siguiendo las reglas del sistema. "
        "Devolvé el mismo JSON con la misma estructura y la misma cantidad de "
        "elementos en cada lista.\n\n"
        + json.dumps(cv.model_dump(), ensure_ascii=False, indent=1)
    )
