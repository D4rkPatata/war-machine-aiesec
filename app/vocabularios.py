"""Vocabularios controlados derivados del Marco de Evaluación 25.26.

IMPORTANTE — lo que SÍ y lo que NO se toma de la rúbrica:

  SÍ  las escalas y los nombres de rol: son vocabulario que el modelo no
      tiene de fábrica. Gemini no sabe qué es un "MCVP"; con esta lista,
      detectar el perfil AIESECer deja de ser adivinanza.

  NO  los pesos (10%, 30%, 15%…) ni los puntajes (0.05, 0.12, 0.30…).
      No están en este archivo ni en ningún otro del proyecto, así que no
      hay forma de que se filtren a un output visible por el usuario.

La rúbrica se usa como checklist blando para decidir SOBRE QUÉ PREGUNTAR,
nunca para clasificar ni puntuar el CV.
"""

from __future__ import annotations

from typing import Literal

# ── Nivel de inglés ──────────────────────────────────────────────────────────
# La rúbrica evalúa en escala CEFR. Solo se asigna nivel si el CV lo dice
# explícitamente: inferir "avanzado" -> C1 sería alucinar.

NivelCEFR = Literal["A1", "A2", "B1", "B2", "C1", "C2"]
NIVELES_CEFR: tuple[str, ...] = ("A1", "A2", "B1", "B2", "C1", "C2")


# ── Perfil AIESECer ──────────────────────────────────────────────────────────
# Siglas exactas que reconoce la rúbrica, con su significado para que el
# modelo pueda mapear el texto del CV a la sigla.

ROLES_AIESEC: dict[str, str] = {
    "TL": "Team Leader",
    "VP": "Vice President de comité local",
    "LCP": "Local Committee President",
    "MCVP": "Member Committee Vice President (oficina nacional)",
    "MCP": "Member Committee President (oficina nacional)",
    "RO": "Regional Office",
    "AI": "AIESEC International (oficina global)",
}

# Cómo suelen escribirse en un CV real, para el matcher determinístico.
ALIAS_ROLES_AIESEC: dict[str, tuple[str, ...]] = {
    "TL": ("team leader", "líder de equipo", "lider de equipo"),
    "VP": ("vice president", "vicepresidente", "vp de", "vp of"),
    "LCP": ("local committee president", "presidente de comité local"),
    "MCVP": ("member committee vice president",),
    "MCP": ("member committee president",),
    "RO": ("regional office",),
    "AI": ("aiesec international",),
}


# ── Experiencia profesional ──────────────────────────────────────────────────
# Cortes de la rúbrica, en meses. Se usan solo para decidir si vale la pena
# preguntar por experiencia adicional, no para asignar un valor.

TRAMOS_EXPERIENCIA_MESES: tuple[int, ...] = (6, 12, 18, 24, 36)


# ── Educación ────────────────────────────────────────────────────────────────
# La rúbrica distingue carrera inconclusa de licenciatura: sirve para detectar
# cuándo falta el título o la fecha de egreso.

#
# Todas las listas de abajo son BILINGÜES: el CV puede entrar en español y
# sale traducido al inglés en la Fase 2c, así que los chequeos de la rúbrica
# tienen que reconocer las dos formas.

PALABRAS_TITULO_COMPLETO: tuple[str, ...] = (
    # español
    "bachiller", "licenciad", "licenciatura", "titulad", "título profesional",
    "titulo profesional", "egresad", "ingenier", "magíster", "magister",
    "maestría", "maestria", "máster", "doctor", "phd", "mba",
    # inglés
    "bachelor", "master", "degree", "graduate", "licentiate", "engineer",
    "doctorate", "postgraduate",
)
PALABRAS_EN_CURSO: tuple[str, ...] = (
    # español
    "en curso", "cursando", "actualidad", "presente", "estudiante",
    "inconclusa", "incompleta", "trunca",
    # inglés
    "in progress", "ongoing", "present", "current", "student", "expected",
    "unfinished", "incomplete",
)


# ── Perfil emprendedor ───────────────────────────────────────────────────────

PALABRAS_EMPRENDIMIENTO: tuple[str, ...] = (
    # español
    "emprend", "fundador", "fundadora", "cofundador", "cofundadora",
    "socio fundador", "negocio propio", "marca propia", "negocio familiar",
    # inglés
    "founder", "co-founder", "cofounder", "startup", "start-up",
    "own business", "entrepreneur", "family business",
)


# ── Voluntariado ─────────────────────────────────────────────────────────────

PALABRAS_VOLUNTARIADO: tuple[str, ...] = (
    # español
    "voluntari", "ad honorem", "ad-honorem", "servicio social", "ong",
    # inglés
    "volunteer", "voluntary", "pro bono", "nonprofit", "non-profit", "ngo",
)


# ── Cursos extra ─────────────────────────────────────────────────────────────

PALABRAS_CURSO: tuple[str, ...] = (
    # español
    "curso", "certificad", "certificac", "diplomad", "taller",
    "especializac", "capacitac", "seminario",
    # inglés
    "course", "certificate", "certification", "diploma", "bootcamp",
    "workshop", "specialization", "training", "seminar",
)
