"""Fase 5 — validador anti-alucinación, dos capas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

TipoEntidad = Literal[
    "empresa", "fecha", "tecnologia", "numero", "certificacion", "otro"
]


class EntidadNoSoportada(BaseModel):
    valor: str
    tipo: TipoEntidad
    ubicacion: str


class ResultadoCapa1(BaseModel):
    """Capa determinística, sin LLM: entidades del output que no aparecen
    literalmente en el CV fuente."""

    aprobado: bool
    entidades_no_soportadas: list[EntidadNoSoportada] = Field(default_factory=list)


class AfirmacionNoSoportada(BaseModel):
    afirmacion: str
    ubicacion: str
    motivo: str


class VeredictoJuez(BaseModel):
    """`response_schema` del LLM-as-judge de la capa 2."""

    aprobado: bool
    afirmaciones_no_soportadas: list[AfirmacionNoSoportada] = Field(
        default_factory=list
    )


class ResultadoValidacion(BaseModel):
    aprobado: bool
    intentos: int
    capa1: ResultadoCapa1
    capa2: VeredictoJuez
    # Texto que se le inyecta al prompt de la Fase 4 en el reintento.
    feedback_para_reintento: str = ""

    def resumen_problemas(self) -> list[str]:
        p = [
            f"{e.ubicacion}: «{e.valor}» ({e.tipo}) no aparece en el CV original"
            for e in self.capa1.entidades_no_soportadas
        ]
        p += [
            f"{a.ubicacion}: «{a.afirmacion}» — {a.motivo}"
            for a in self.capa2.afirmaciones_no_soportadas
        ]
        return p
