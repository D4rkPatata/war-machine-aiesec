"""Fase 7 — render del .docx final.

Los placeholders "[FALTA COMPLETAR]" se inyectan ACÁ y en ningún otro lado.
El LLM nunca ve ese texto: si lo viera en el JSON de entrada podría tratarlo
como un dato real o, peor, intentar "ayudar" rellenándolo. Al meterlo recién
en el render, el validador de la Fase 5 trabaja siempre sobre datos limpios.

Dos reglas más sobre placeholders:
  - Van en campos sueltos (contacto, fechas), nunca en secciones enteras. Si
    no hay voluntariados, la sección desaparece y eso se convierte en una
    pregunta de la Fase 6. Un CV que la persona va a mandar a un reclutador
    no puede tener un encabezado vacío con un cartel abajo.
  - Salen en rojo y negrita: es imposible mandar el CV sin verlos.

La plantilla es "tonta" a propósito: toda la lógica de formato vive acá, en
Python, donde se puede testear sin abrir Word.
"""

from __future__ import annotations

import base64
import io
import re
import unicodedata

from docxtpl import DocxTemplate, RichText

from ..fechas import formatear_rango
from ..logging_conf import LoggerCorrida
from ..plantilla import plantilla_bytes
from ..schemas.generacion import CVGenerado

TEXTO_FALTA = "[FALTA COMPLETAR]"
ROJO = "C00000"


class ErrorRender(Exception):
    pass


def _clave(texto: str | None) -> str:
    return re.sub(r"\s+", " ", (texto or "").strip().lower())


def _rt(valor: str | None, etiqueta: str, faltantes: list[str]) -> RichText:
    """Valor real, o placeholder rojo si no hay dato."""
    if valor and str(valor).strip():
        return RichText(str(valor).strip())
    faltantes.append(etiqueta)
    return RichText(TEXTO_FALTA, color=ROJO, bold=True)


def _contacto(cv: CVGenerado, faltantes: list[str]) -> RichText:
    """Línea de contacto: email | teléfono | LinkedIn | país.

    Se arma como un solo RichText porque los campos faltantes tienen que ir
    en rojo de forma individual, no la línea entera.
    """
    c = cv.datos_contacto
    campos = [
        (c.email, "email"),
        (c.telefono, "teléfono"),
        (_acortar_linkedin(c.linkedin), "LinkedIn"),
        (c.pais, "país"),
    ]
    r = RichText()
    for i, (valor, etiqueta) in enumerate(campos):
        if i:
            r.add("  |  ")
        if valor and str(valor).strip():
            r.add(str(valor).strip())
        else:
            faltantes.append(etiqueta)
            r.add(TEXTO_FALTA, color=ROJO, bold=True)
    return r


def _limpiar(texto: str) -> str:
    """Normaliza texto que viene del CV fuente.

    Los PDFs suelen arrastrar marcadores de viñeta dentro del propio texto
    cuando dos bullets se fusionan al extraerlos. Solo se toca puntuación
    suelta: nunca se altera el contenido.
    """
    t = re.sub(r"\s+", " ", (texto or "").strip())
    t = re.sub(r"^[-•*·]\s*", "", t)
    t = re.sub(r"\s+[-•*·]\s+", ". ", t)
    return re.sub(r"\.\s*\.", ".", t).strip()


def _acortar_linkedin(url: str | None) -> str:
    """Un LinkedIn completo parte en dos la línea de contacto. Se le sacan el
    protocolo y el www, que nadie necesita ver."""
    if not url:
        return ""
    return re.sub(r"^https?://(www\.)?", "", url.strip()).rstrip("/")


def _nombre_archivo(nombre: str, puesto: str = "") -> str:
    """Nombre de archivo seguro en cualquier sistema operativo."""
    base = f"CV_{nombre}_{puesto}".strip("_ ")
    base = unicodedata.normalize("NFKD", base)
    base = "".join(c for c in base if not unicodedata.combining(c))
    base = re.sub(r"[^A-Za-z0-9]+", "_", base).strip("_")
    return f"{(base or 'CV_adaptado')[:80]}.docx"


def construir_contexto(cv: CVGenerado) -> tuple[dict, list[str]]:
    """CVGenerado -> contexto plano para docxtpl, y lista de campos faltantes.

    Separado del render para poder testearlo sin tocar archivos.
    """
    faltantes: list[str] = []

    contexto = {
        "nombre": _rt(cv.datos_contacto.nombre, "nombre", faltantes),
        "contacto": _contacto(cv, faltantes),
        "resumen_perfil": _limpiar(cv.resumen_perfil),
        "educacion": [
            {
                "institucion": e.institucion,
                "titulo": e.titulo,
                "fechas": _rt(
                    formatear_rango(e.fecha_inicio, e.fecha_fin),
                    f"fechas de {e.institucion[:30]}",
                    faltantes,
                ),
            }
            for e in cv.educacion
        ],
        "experiencia_laboral": [
            {
                "empresa": x.empresa,
                # Cuando el CV no declara empleador, la extracción deja el
                # cargo también en `empresa` y saldría repetido en dos líneas.
                "cargo": "" if _clave(x.cargo) == _clave(x.empresa) else x.cargo,
                "fechas": _rt(
                    formatear_rango(x.fecha_inicio, x.fecha_fin),
                    f"fechas de {x.empresa[:30]}",
                    faltantes,
                ),
                "descripcion": _limpiar(x.descripcion),
                "logros": [
                    _limpiar(l.texto) for l in x.logros if l.texto.strip()
                ],
            }
            for x in cv.experiencia_laboral
        ],
        "voluntariados": [
            {
                "organizacion": v.organizacion,
                "rol": v.rol,
                "fecha": _rt(
                    v.fecha, f"fecha de {v.organizacion[:30]}", faltantes
                ),
                "descripcion": _limpiar(v.descripcion),
            }
            for v in cv.voluntariados
        ],
        "conocimientos": [c.strip() for c in cv.conocimientos if c.strip()],
        # Los idiomas se aplanan acá: la plantilla solo pinta strings.
        "idiomas": [f"{i.idioma} – {i.nivel}".strip(" –") for i in cv.idiomas],
    }

    if not cv.resumen_perfil or not cv.resumen_perfil.strip():
        faltantes.append("resumen de perfil")

    return contexto, faltantes


def ejecutar(
    cv: CVGenerado, *, log: LoggerCorrida, puesto: str = ""
) -> tuple[bytes, str, list[str]]:
    """Devuelve (bytes del .docx, nombre de archivo, campos incompletos)."""
    contexto, faltantes = construir_contexto(cv)

    try:
        # La plantilla se construye en proceso, no se lee de disco: en
        # serverless un archivo que no es .py depende de que el bundler lo
        # incluya, y ese fue el modo de falla que rompió el primer deploy.
        doc = DocxTemplate(io.BytesIO(plantilla_bytes()))
        doc.render(contexto)
        buffer = io.BytesIO()
        doc.save(buffer)
    except Exception as e:  # noqa: BLE001
        log.fase_error(7, f"docxtpl falló: {e}")
        raise ErrorRender(
            "No se pudo armar el documento final. Revisá que la plantilla no "
            "esté corrupta."
        ) from e

    datos = buffer.getvalue()
    nombre = _nombre_archivo(cv.datos_contacto.nombre or "", puesto)

    log.fase(
        7,
        "docx generado",
        kb=len(datos) // 1024,
        archivo=nombre,
        campos_incompletos=len(faltantes),
    )
    return datos, nombre, faltantes


def a_base64(datos: bytes) -> str:
    """El .docx vuelve embebido en el JSON: sin storage, sin archivos
    temporales que limpiar, sin URLs que expiren. Son ~40 KB."""
    return base64.b64encode(datos).decode("ascii")
