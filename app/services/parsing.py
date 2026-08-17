"""Fase 1 — parsing del CV subido.

El texto que sale de acá se guarda sin tocar: es la fuente de verdad para
auditar el resto del pipeline.

Decisión importante: LOS PDF SIEMPRE SE MANDAN COMO BINARIO A GEMINI.

Extraer texto de un PDF con PyMuPDF funciona bien en un documento de una
columna, pero los CVs reales casi nunca lo son. Con una plantilla de dos
columnas —barra lateral con contacto y skills, cuerpo con la experiencia— el
texto sale con el orden de lectura destrozado: el header "EDUCATION" aparece
arriba pero su contenido queda al final, la barra lateral se intercala en el
medio de una experiencia laboral, y "WORK EXPERIENCE" termina siendo la
última línea del archivo.

Eso no es un problema de extracción sino de que un PDF no tiene orden de
lectura: tiene cajas de texto con coordenadas. Gemini lee el PDF con su
disposición visual y reconstruye el orden correcto, así que se le manda el
binario y se le pasa el texto extraído solo como apoyo para la ortografía
exacta de nombres propios.

El texto extraído se conserva igual, como artefacto de auditoría. El mismo
camino cubre el caso del PDF escaneado, que extrae 0 caracteres.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import fitz  # PyMuPDF
from google.genai import types

from ..config import get_settings
from ..logging_conf import LoggerCorrida

EXTENSIONES = (".pdf", ".docx")


class ErrorParsing(Exception):
    """Error de parsing con mensaje listo para mostrarle al usuario."""


@dataclass
class CVCrudo:
    """Resultado de la Fase 1."""

    texto: str
    # Para PDFs, el binario que Gemini lee con su disposición visual.
    parte_binaria: types.Part | None = None
    modo: str = "texto"  # "texto" | "pdf_nativo" | "pdf_escaneado" | "pegado"
    avisos: list[str] = field(default_factory=list)

    def partes(self) -> list:
        """Contenido listo para pasarle a Gemini."""
        if self.parte_binaria is None:
            return [self.texto]

        instruccion = (
            "Arriba está el CV en PDF. Leelo respetando su disposición visual: "
            "si tiene dos columnas o una barra lateral, cada bloque pertenece a "
            "la sección bajo la que está ubicado VISUALMENTE, no al orden en que "
            "aparezca el texto extraído."
        )
        if not self.texto:
            return [self.parte_binaria, instruccion]
        return [
            self.parte_binaria,
            instruccion
            + "\n\nComo apoyo, este es el texto crudo extraído del mismo PDF. "
            "Su ORDEN puede estar mezclado y no es confiable, pero la "
            "ortografía exacta de nombres, empresas y fechas sí lo es:\n\n"
            f"--- TEXTO CRUDO ---\n{self.texto}\n--- FIN ---",
        ]


def _limpiar(texto: str) -> str:
    """Normaliza el texto sin alterar su contenido.

    Solo toca espaciado: los PDFs suelen traer saltos de línea sueltos y
    espacios duros que ensucian el prompt sin aportar nada.
    """
    texto = texto.replace("\xa0", " ").replace("​", "")
    texto = re.sub(r"[ \t]+", " ", texto)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()


def extraer_pdf(datos: bytes) -> str:
    partes = []
    with fitz.open(stream=datos, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ErrorParsing(
                "El PDF está protegido con contraseña. Subí una versión sin "
                "protección o pegá el texto del CV."
            )
        for pagina in doc:
            partes.append(pagina.get_text())
    return _limpiar("\n".join(partes))


def extraer_docx(datos: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(datos))
    partes = [p.text for p in doc.paragraphs if p.text.strip()]
    # Muchas plantillas de CV maquetan con tablas; sin esto se pierde medio CV.
    for tabla in doc.tables:
        for fila in tabla.rows:
            for celda in fila.cells:
                if celda.text.strip():
                    partes.append(celda.text.strip())
    return _limpiar("\n".join(partes))


def parsear(
    datos: bytes, nombre_archivo: str, *, log: LoggerCorrida
) -> CVCrudo:
    cfg = get_settings()
    nombre = (nombre_archivo or "").lower()

    if not datos:
        raise ErrorParsing("El archivo llegó vacío.")
    if len(datos) > cfg.max_bytes_archivo:
        mb = cfg.max_bytes_archivo // (1024 * 1024)
        raise ErrorParsing(f"El archivo pesa más de {mb} MB.")
    if not nombre.endswith(EXTENSIONES):
        raise ErrorParsing("Solo se aceptan archivos PDF o DOCX.")

    avisos: list[str] = []

    if nombre.endswith(".pdf"):
        try:
            texto = extraer_pdf(datos)
        except ErrorParsing:
            raise
        except Exception as e:  # noqa: BLE001
            log.fase_error(1, f"PyMuPDF falló: {e}")
            raise ErrorParsing(
                "No se pudo leer el PDF. Verificá que no esté dañado."
            ) from e

        escaneado = len(texto) < cfg.min_chars_texto_pdf
        if escaneado:
            avisos.append(
                "El PDF parece escaneado, así que se leyó como imagen. Si algún "
                "dato salió mal, subí el CV en Word o pegá el texto."
            )
        if len(texto) > cfg.max_chars_cv:
            texto = texto[: cfg.max_chars_cv]

        log.fase(
            1,
            "parsing ok",
            modo="pdf_escaneado" if escaneado else "pdf_nativo",
            chars=len(texto),
            kb=len(datos) // 1024,
            archivo=nombre[-30:],
        )
        return CVCrudo(
            texto=texto,
            parte_binaria=types.Part.from_bytes(
                data=datos, mime_type="application/pdf"
            ),
            modo="pdf_escaneado" if escaneado else "pdf_nativo",
            avisos=avisos,
        )
    else:
        try:
            texto = extraer_docx(datos)
        except Exception as e:  # noqa: BLE001
            log.fase_error(1, f"python-docx falló: {e}")
            raise ErrorParsing(
                "No se pudo leer el DOCX. Verificá que sea un Word válido "
                "(el formato .doc antiguo no sirve)."
            ) from e

        if len(texto) < cfg.min_chars_texto_pdf:
            raise ErrorParsing(
                "El documento no tiene texto suficiente para analizar. "
                "¿Subiste el archivo correcto?"
            )

    if len(texto) > cfg.max_chars_cv:
        log.fase(1, "CV recortado por longitud", original=len(texto))
        avisos.append(
            "El CV es muy largo y se analizó solo la primera parte. "
            "Un CV efectivo no debería pasar de 2 páginas."
        )
        texto = texto[: cfg.max_chars_cv]

    log.fase(1, "parsing ok", modo="texto", chars=len(texto), archivo=nombre[-30:])
    return CVCrudo(texto=texto, modo="texto", avisos=avisos)


def desde_texto(texto: str, *, log: LoggerCorrida) -> CVCrudo:
    """Cuando el usuario pega el CV en vez de subirlo."""
    cfg = get_settings()
    limpio = _limpiar(texto)
    if len(limpio) < cfg.min_chars_texto_pdf:
        raise ErrorParsing(
            "El texto del CV es demasiado corto para analizarlo."
        )
    avisos = []
    if len(limpio) > cfg.max_chars_cv:
        limpio = limpio[: cfg.max_chars_cv]
        avisos.append("El CV es muy largo y se analizó solo la primera parte.")
    log.fase(1, "parsing ok", modo="pegado", chars=len(limpio))
    return CVCrudo(texto=limpio, modo="pegado", avisos=avisos)
