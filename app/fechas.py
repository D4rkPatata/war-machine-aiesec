"""Parseo y formateo de fechas de CV, sin LLM.

Un CV escribe fechas de mil formas: "2019", "Ene 2023", "03/2021",
"marzo de 2020", "2025 - Actualidad". Esto las lleva a (año, mes) para poder
calcular meses de experiencia de forma determinística, y las devuelve a un
formato uniforme para el render.

Si una fecha no se puede parsear se devuelve None: nunca se inventa un valor.
El texto original siempre se conserva para mostrarlo tal cual lo escribió la
persona.
"""

from __future__ import annotations

import re
from datetime import date

MESES: dict[str, int] = {
    "ene": 1, "enero": 1, "jan": 1, "january": 1,
    "feb": 2, "febrero": 2, "february": 2,
    "mar": 3, "marzo": 3, "march": 3,
    "abr": 4, "abril": 4, "apr": 4, "april": 4,
    "may": 5, "mayo": 5,
    "jun": 6, "junio": 6, "june": 6,
    "jul": 7, "julio": 7, "july": 7,
    "ago": 8, "agosto": 8, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "septiembre": 9, "setiembre": 9, "september": 9,
    "oct": 10, "octubre": 10, "october": 10,
    "nov": 11, "noviembre": 11, "november": 11,
    "dic": 12, "diciembre": 12, "dec": 12, "december": 12,
}

PALABRAS_ACTUAL = (
    "actualidad", "actual", "presente", "present", "hoy", "current", "now",
    "a la fecha", "en curso",
)

_RE_ANIO = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
_RE_MES_ANIO_NUM = re.compile(r"\b(0?[1-9]|1[0-2])[/\-.](19[5-9]\d|20[0-4]\d)\b")
_RE_ANIO_MES_NUM = re.compile(r"\b(19[5-9]\d|20[0-4]\d)[/\-.](0?[1-9]|1[0-2])\b")


def es_actual(texto: str | None) -> bool:
    if not texto:
        return False
    bajo = texto.strip().lower()
    return any(pal in bajo for pal in PALABRAS_ACTUAL)


def es_placeholder(texto: str | None) -> bool:
    """True si el texto es un marcador sin completar, no una fecha real.

    Muchas plantillas de CV se entregan con "xx/xxxx" o "mm/aaaa" sin
    reemplazar. Sin esto se renderizan literales en el CV final, que es peor
    que dejar el campo vacío: al menos vacío sale como [FALTA COMPLETAR].
    """
    if not texto:
        return False
    limpio = texto.strip().lower()
    if not limpio:
        return False
    # "Present" / "Actualidad" son fechas válidas y no tienen dígitos: hay que
    # descartarlas antes del chequeo de abajo, o se pierde el "– Present" de
    # todos los trabajos actuales.
    if es_actual(limpio):
        return False
    # Sin un solo dígito real, no puede ser una fecha.
    if not any(c.isdigit() for c in limpio):
        return True
    return bool(re.fullmatch(r"[x\s/\-–.]*", limpio))


def parsear(texto: str | None, *, hoy: date | None = None) -> tuple[int, int] | None:
    """Devuelve (año, mes) o None. Si no hay mes explícito asume enero, que es
    el sesgo conservador: no infla los meses de experiencia calculados."""
    if not texto or not texto.strip() or es_placeholder(texto):
        return None

    if es_actual(texto):
        hoy = hoy or date.today()
        return (hoy.year, hoy.month)

    bajo = texto.strip().lower()

    if m := _RE_ANIO_MES_NUM.search(bajo):
        return (int(m.group(1)), int(m.group(2)))
    if m := _RE_MES_ANIO_NUM.search(bajo):
        return (int(m.group(2)), int(m.group(1)))

    anio_m = _RE_ANIO.search(bajo)
    if not anio_m:
        return None
    anio = int(anio_m.group(1))

    for nombre, num in MESES.items():
        if re.search(rf"\b{nombre}\b", bajo):
            return (anio, num)
    return (anio, 1)


def meses_entre(
    inicio: str | None, fin: str | None, *, hoy: date | None = None
) -> int | None:
    """Meses entre dos fechas de CV. None si no se puede determinar."""
    a = parsear(inicio, hoy=hoy)
    if a is None:
        return None
    b = parsear(fin, hoy=hoy) if fin else None
    if b is None:
        # Sin fecha de fin, solo asumimos "hasta hoy" si el texto lo dice.
        if not es_actual(fin):
            return None
        hoy = hoy or date.today()
        b = (hoy.year, hoy.month)
    total = (b[0] - a[0]) * 12 + (b[1] - a[1])
    return max(total, 0)


def formatear_rango(inicio: str | None, fin: str | None) -> str:
    """Rango listo para el .docx. Preserva el texto original del CV; solo
    normaliza el separador. Devuelve "" si no hay nada, para que la Fase 7
    ponga el placeholder."""
    i = "" if es_placeholder(inicio) else (inicio or "").strip()
    f = "" if es_placeholder(fin) else (fin or "").strip()
    if i and f:
        return f"{i} – {f}"
    return i or f or ""
