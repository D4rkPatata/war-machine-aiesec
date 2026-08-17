"""Fase 2a — CV original extraído a JSON.

Esta clase es literalmente el `response_schema` que se le pasa a Gemini, y es
la FUENTE DE VERDAD de todo el pipeline: la Fase 4 solo puede usar lo que esté
acá, y la Fase 5 valida contra esto.

Regla de extracción: se copia TAL CUAL está en el CV. No se corrige redacción,
no se completan fechas faltantes, no se infiere nivel de idioma. Lo que no
aparece queda en null o [].
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ..vocabularios import NivelCEFR

TipoEducacion = Literal["pregrado", "posgrado", "curso"]


class DatosContacto(BaseModel):
    nombre: str
    email: str | None = None
    telefono: str | None = None
    linkedin: str | None = None
    pais: str | None = None


class Educacion(BaseModel):
    institucion: str
    titulo: str
    fecha_inicio: str | None = None
    fecha_fin: str | None = None
    tipo: TipoEducacion


class Experiencia(BaseModel):
    empresa: str
    cargo: str
    fecha_inicio: str | None = None
    fecha_fin: str | None = None
    descripcion: str
    logros: list[str] = Field(default_factory=list)


class Voluntariado(BaseModel):
    organizacion: str
    rol: str
    fecha: str | None = None
    descripcion: str


class Idioma(BaseModel):
    idioma: str
    # Texto literal del CV: "Intermedio (B2)", "Nativo", "Avanzado".
    nivel: str
    # Solo si el CV trae el código explícito. "Intermedio (B2)" -> "B2";
    # "Inglés avanzado" -> None, porque mapearlo sería inferir.
    nivel_cefr: NivelCEFR | None = None


class PerfilEmprendedor(BaseModel):
    tiene_experiencia: bool = False
    detalle: str | None = None


class PerfilAiesecer(BaseModel):
    # Siglas de vocabularios.ROLES_AIESEC (TL, VP, LCP, MCVP, MCP, RO, AI).
    roles_detectados: list[str] = Field(default_factory=list)
    detalle: str | None = None


class CVExtraido(BaseModel):
    datos_contacto: DatosContacto
    resumen_perfil: str | None = None
    educacion: list[Educacion] = Field(default_factory=list)
    experiencia_laboral: list[Experiencia] = Field(default_factory=list)
    voluntariados: list[Voluntariado] = Field(default_factory=list)
    conocimientos: list[str] = Field(default_factory=list)
    idiomas: list[Idioma] = Field(default_factory=list)
    soft_skills_mencionadas: list[str] = Field(default_factory=list)
    hard_skills_mencionadas: list[str] = Field(default_factory=list)
    perfil_emprendedor: PerfilEmprendedor = Field(default_factory=PerfilEmprendedor)
    perfil_aiesecer: PerfilAiesecer = Field(default_factory=PerfilAiesecer)

    def texto_por_ruta(self) -> dict[str, str]:
        """Mapa ruta -> texto de cada dato verificable del CV.

        La "ruta" (`experiencia_laboral[0].logros[1]`) es el identificador
        canónico que usa el `source_ref` de la Fase 4 y las evidencias de la
        Fase 3. Tener un solo lugar que las genere evita que se desincronicen.
        """
        m: dict[str, str] = {}
        if self.resumen_perfil:
            m["resumen_perfil"] = self.resumen_perfil
        for i, e in enumerate(self.educacion):
            m[f"educacion[{i}]"] = f"{e.institucion} — {e.titulo}"
        for i, x in enumerate(self.experiencia_laboral):
            m[f"experiencia_laboral[{i}]"] = f"{x.cargo} en {x.empresa}. {x.descripcion}"
            for j, l in enumerate(x.logros):
                m[f"experiencia_laboral[{i}].logros[{j}]"] = l
        for i, v in enumerate(self.voluntariados):
            m[f"voluntariados[{i}]"] = f"{v.rol} en {v.organizacion}. {v.descripcion}"
        for i, c in enumerate(self.conocimientos):
            m[f"conocimientos[{i}]"] = c
        for i, idi in enumerate(self.idiomas):
            m[f"idiomas[{i}]"] = f"{idi.idioma}: {idi.nivel}"
        for i, s in enumerate(self.soft_skills_mencionadas):
            m[f"soft_skills_mencionadas[{i}]"] = s
        for i, s in enumerate(self.hard_skills_mencionadas):
            m[f"hard_skills_mencionadas[{i}]"] = s
        return m
