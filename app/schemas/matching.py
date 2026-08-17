"""Fase 3 — resultado del matching determinístico.

Nada de esto va a un LLM como schema de salida: la Fase 3 no usa LLM para
decidir, solo embeddings + comparación léxica. Sí se le pasa como CONTEXTO a
las Fases 4 y 6.

Sobre la rúbrica: acá solo viven los NOMBRES de las 9 categorías y un estado
cualitativo. Los pesos y puntajes del Marco de Evaluación no existen en el
código del proyecto.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

EstadoMatch = Literal["match_directo", "match_parcial", "gap"]
TipoRequisito = Literal["obligatorio", "deseable", "responsabilidad"]

CategoriaRubrica = Literal[
    "nivel_ingles",
    "experiencia_profesional",
    "educacion",
    "cursos_extra",
    "perfil_aiesecer",
    "voluntariado",
    "perfil_emprendedor",
    "soft_skills",
    "hard_skills",
]

# Cómo nombrar cada categoría cuando se le habla a la persona. Se usa solo
# para dar contexto al prompt de la Fase 6, nunca se imprime tal cual.
ETIQUETA_CATEGORIA: dict[str, str] = {
    "nivel_ingles": "nivel de inglés",
    "experiencia_profesional": "experiencia profesional",
    "educacion": "formación académica",
    "cursos_extra": "cursos o certificaciones adicionales",
    "perfil_aiesecer": "trayectoria dentro de AIESEC",
    "voluntariado": "voluntariado",
    "perfil_emprendedor": "experiencia emprendedora",
    "soft_skills": "habilidades blandas",
    "hard_skills": "habilidades técnicas",
}


class Evidencia(BaseModel):
    """Un pedazo del CV que respalda (total o parcialmente) un requisito."""

    # Ruta canónica: "experiencia_laboral[0].logros[1]". Es el mismo formato
    # que usa el source_ref de la Fase 4.
    ruta: str
    texto: str
    score: float  # interno, nunca sale al usuario


class ResultadoRequisito(BaseModel):
    requisito: str
    tipo: TipoRequisito
    estado: EstadoMatch
    evidencias: list[Evidencia] = Field(default_factory=list)  # top-3


class SenalRubrica(BaseModel):
    """Señal blanda por categoría de la rúbrica.

    `vale_preguntar` es el único switch que mira la Fase 6. No hay puntaje, no
    hay umbral numérico expuesto: es "esto conviene mencionarlo" o no.
    """

    categoria: CategoriaRubrica
    estado: Literal["presente", "parcial", "ausente"]
    detalle: str  # nota interna: "no se detectó nivel CEFR explícito"
    vale_preguntar: bool


class ResultadoMatching(BaseModel):
    requisitos: list[ResultadoRequisito] = Field(default_factory=list)
    senales: list[SenalRubrica] = Field(default_factory=list)
    # Rutas del CV que la Fase 4 debe priorizar al reordenar.
    rutas_prioritarias: list[str] = Field(default_factory=list)

    def gaps(self) -> list[ResultadoRequisito]:
        return [r for r in self.requisitos if r.estado == "gap"]

    def parciales(self) -> list[ResultadoRequisito]:
        return [r for r in self.requisitos if r.estado == "match_parcial"]

    def senales_a_preguntar(self) -> list[SenalRubrica]:
        return [s for s in self.senales if s.vale_preguntar]
