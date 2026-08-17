"""Fase 6 — preguntas de mejora y correo al EP, en una sola llamada.

Las dos cosas salen del mismo material (gaps + señales), así que pedirlas
juntas ahorra una llamada de cuota y garantiza que el correo y la lista de
sugerencias no se contradigan.

Prohibido en TODO lo que sale de acá: puntajes, porcentajes, pesos, nombres
de categorías de la rúbrica o cualquier referencia al sistema de evaluación
interno.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SugerenciaMejora(BaseModel):
    texto: str
    tipo: Literal["pregunta", "sugerencia"]
    # Requisito de la oportunidad que la originó. Sirve para agrupar en el
    # frontend y para debuggear la Fase 3.
    requisito_relacionado: str


class PaqueteFeedback(BaseModel):
    """Lo que el modelo devuelve.

    Del correo se le piden solo los tres párrafos de prosa. El armado (saludo,
    viñetas, firma, saltos de línea) lo hace el código en `feedback.py`.
    Motivo: pidiéndole el cuerpo entero, el modelo devolvía todo en una sola
    línea sin saltos, y reescribía las preguntas con peor ortografía que la de
    `sugerencias`. Armándolo nosotros, el correo y la lista de sugerencias no
    pueden divergir.
    """

    sugerencias: list[SugerenciaMejora] = Field(default_factory=list)
    asunto_correo: str
    # Párrafo 1: reconoce lo que el CV sí tiene y qué se ajustó.
    correo_reconocimiento: str
    # Párrafo 2: introduce la lista de preguntas.
    correo_introduccion: str
    # Párrafo 3: cierre y llamado a la acción.
    correo_cierre: str
