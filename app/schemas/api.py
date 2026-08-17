"""Contratos de entrada/salida de los dos endpoints.

El pipeline se parte en dos llamadas (analizar / generar) por dos razones:
  - Timeout: 7 fases seguidas con reintentos del validador pueden pasar el
    límite de una función serverless.
  - UX: el usuario ve progreso real en vez de un spinner de 40 segundos.

El estado intermedio viaja por el navegador (no hay base de datos). Son los
datos del propio CV del usuario, y los `score` numéricos se filtran antes de
salir para que nada que huela a puntaje llegue al cliente.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from .cv import CVExtraido
from .feedback import SugerenciaMejora
from .matching import ResultadoMatching
from .oportunidad import OportunidadExtraida


class DatosEP(BaseModel):
    ep_name: str = ""
    ep_email: str = ""
    reviewer_name: str = ""
    opp_name: str = ""


class RespuestaAnalisis(BaseModel):
    corrida_id: str
    cv_json: CVExtraido
    jd_json: OportunidadExtraida
    matching: ResultadoMatching
    avisos: list[str] = Field(default_factory=list)


class PeticionGeneracion(BaseModel):
    corrida_id: str
    cv_json: CVExtraido
    jd_json: OportunidadExtraida
    matching: ResultadoMatching
    datos_ep: DatosEP = Field(default_factory=DatosEP)


class ResumenValidacion(BaseModel):
    aprobado: bool
    intentos: int
    # Cantidad de problemas que quedaron sin resolver tras agotar reintentos.
    # No se detalla al usuario: se loguea. Sirve para pintar una advertencia.
    problemas_restantes: int = 0


class RespuestaGeneracion(BaseModel):
    corrida_id: str
    docx_base64: str
    filename: str
    sugerencias: list[SugerenciaMejora] = Field(default_factory=list)
    asunto_correo: str = ""
    cuerpo_correo: str = ""
    # Campos que salieron con "[FALTA COMPLETAR]" en el .docx.
    campos_incompletos: list[str] = Field(default_factory=list)
    validacion: ResumenValidacion
    avisos: list[str] = Field(default_factory=list)


class RespuestaError(BaseModel):
    detail: str
    corrida_id: str | None = None
