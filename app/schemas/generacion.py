"""Fase 4 — CV reescrito para la oportunidad, con trazabilidad obligatoria.

Este es el `response_schema` de la llamada de generación. La diferencia clave
con `CVExtraido` es la trazabilidad: cada texto reescrito declara de qué dato
original salió. Sin eso, la Fase 5 no puede auditar nada.

════ POR QUÉ LA TRAZA ES POR CONTENIDO Y NO POR ÍNDICE ════

La primera versión usaba rutas tipo "experiencia_laboral[0].logros[1]".
Falló en producción de la peor manera posible: el trabajo de esta fase es
REORDENAR las experiencias, y al reordenarlas el modelo emitía el índice de
la posición NUEVA, no la original. El código restauraba entonces el nombre de
una empresa sobre los logros de otra, fabricando una atribución falsa que el
CV original no tenía. Un índice es una referencia que cambia de significado
justo cuando la fase hace su trabajo.

Ahora la referencia es el CONTENIDO literal del dato original: el nombre
exacto de la empresa, y el texto exacto del bullet. Eso es estable frente a
cualquier reordenamiento, se puede verificar contra el CV fuente con una
comparación de strings, y si el modelo lo inventa se detecta al instante
porque no va a existir en el original.

El modelo NO reescribe datos_contacto, educación ni voluntariados: esos se
copian literales del CV fuente. Cuanto menos superficie tenga el LLM, menos
lugar hay donde alucinar.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from .cv import DatosContacto, Educacion, Idioma, Voluntariado


class LogroReescrito(BaseModel):
    texto: str
    # El bullet ORIGINAL del CV fuente, copiado literal. Es la referencia:
    # permite verificar por comparación de strings de qué logro salió éste, y
    # a qué experiencia pertenece realmente.
    source_texto: str


class ExperienciaGenerada(BaseModel):
    # Nombre EXACTO de la empresa en el CV fuente. Es la clave por la que el
    # código reencuentra la experiencia original, sin depender del orden.
    source_empresa: str
    empresa: str
    cargo: str
    fecha_inicio: str | None = None
    fecha_fin: str | None = None
    descripcion: str
    # Descripción ORIGINAL de esa experiencia, copiada literal.
    source_descripcion: str
    logros: list[LogroReescrito] = Field(default_factory=list)


class CVGenerado(BaseModel):
    datos_contacto: DatosContacto
    resumen_perfil: str
    # Fragmentos literales del CV fuente que respaldan lo que afirma el
    # resumen. La Fase 5 los usa para auditar el párrafo más propenso a
    # inventar cosas.
    resumen_fuentes: list[str] = Field(default_factory=list)
    educacion: list[Educacion] = Field(default_factory=list)
    experiencia_laboral: list[ExperienciaGenerada] = Field(default_factory=list)
    voluntariados: list[Voluntariado] = Field(default_factory=list)
    conocimientos: list[str] = Field(default_factory=list)
    idiomas: list[Idioma] = Field(default_factory=list)

    def textos_generados(self) -> dict[str, str]:
        """Mapa ubicación -> texto de todo lo que el LLM redactó. Es lo único
        que la Fase 5 tiene que auditar."""
        m = {"resumen_perfil": self.resumen_perfil}
        for x in self.experiencia_laboral:
            clave = x.empresa or x.source_empresa
            m[f"{clave} · descripción"] = x.descripcion
            for j, l in enumerate(x.logros):
                m[f"{clave} · logro {j + 1}"] = l.texto
        return m

    def pares_para_auditar(self) -> list[tuple[str, str, str]]:
        """(ubicación, texto original, texto reescrito) de cada reformulación.

        Poner el original al lado del reescrito es lo que le permite al juez
        de la Fase 5 decidir con el par a la vista, en vez de tener que
        buscarlo dentro del CV entero.
        """
        pares: list[tuple[str, str, str]] = []
        for x in self.experiencia_laboral:
            clave = x.empresa or x.source_empresa
            pares.append(
                (f"{clave} · descripción", x.source_descripcion, x.descripcion)
            )
            for j, l in enumerate(x.logros):
                pares.append((f"{clave} · logro {j + 1}", l.source_texto, l.texto))
        return pares
