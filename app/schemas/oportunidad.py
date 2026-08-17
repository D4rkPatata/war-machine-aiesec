"""Fase 2b — descripción del puesto extraída a JSON."""

from __future__ import annotations

from pydantic import BaseModel, Field


class OportunidadExtraida(BaseModel):
    titulo_puesto: str
    responsabilidades: list[str] = Field(default_factory=list)
    requisitos_obligatorios: list[str] = Field(default_factory=list)
    requisitos_deseables: list[str] = Field(default_factory=list)
    nivel_ingles_requerido: str | None = None
    modalidad: str | None = None
    seniority_estimado: str | None = None

    def items_a_evaluar(self) -> list[tuple[str, str]]:
        """(texto, tipo) de todo lo que la Fase 3 tiene que buscar en el CV."""
        items: list[tuple[str, str]] = []
        for r in self.requisitos_obligatorios:
            items.append((r, "obligatorio"))
        for r in self.requisitos_deseables:
            items.append((r, "deseable"))
        for r in self.responsabilidades:
            items.append((r, "responsabilidad"))
        return items
