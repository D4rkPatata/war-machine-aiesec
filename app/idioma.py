"""Detección de idioma español/inglés, sin dependencias.

Alcanza con contar palabras funcionales: son las más frecuentes de cualquier
texto y no se solapan entre los dos idiomas. Una librería como langdetect
haría lo mismo con más peso en el bundle.

Solo distingue español de inglés porque son los únicos dos idiomas que el
sistema maneja. Ante la duda devuelve "es", que es el caso más común de
entrada.
"""

from __future__ import annotations

import re

_ES = {
    "de", "la", "el", "en", "y", "los", "las", "del", "con", "para", "por",
    "una", "un", "que", "se", "su", "sus", "es", "como", "más", "mas", "al",
    "desde", "hasta", "sobre", "entre", "años", "anos", "empresa", "gestión",
    "gestion", "experiencia", "actualidad", "trabajo", "durante",
}
_EN = {
    "the", "and", "of", "in", "to", "for", "with", "on", "at", "as", "by",
    "from", "is", "was", "were", "an", "that", "this", "which", "their",
    "years", "company", "management", "experience", "present", "work",
    "during", "through", "across",
}


def detectar(texto: str) -> str:
    """Devuelve "es" o "en"."""
    palabras = re.findall(r"[a-záéíóúñü]+", texto.lower())
    if not palabras:
        return "es"

    es = sum(1 for p in palabras if p in _ES)
    en = sum(1 for p in palabras if p in _EN)

    # Caracteres exclusivos del español: si aparecen en cantidad, desempatan.
    if len(re.findall(r"[ñáéíóú¿¡]", texto.lower())) > 3:
        es += 5

    return "en" if en > es else "es"


def es_ingles(texto: str) -> bool:
    return detectar(texto) == "en"
