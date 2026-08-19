"""Tokenización y stemming liviano para español.

No es un stemmer lingüístico serio (Snowball haría mejor trabajo), pero
Snowball vive en nltk y arrastra corpus que no entran en el bundle de Vercel.
Para lo que hace falta acá —reconocer que "redactar" y "redacción" son la
misma raíz— alcanza de sobra.
"""

from __future__ import annotations

import re
import unicodedata

# Palabras que aparecen en cualquier requisito y no discriminan nada.
VACIAS = {
    "para", "con", "una", "uno", "los", "las", "del", "que", "por", "como",
    "mas", "sus", "sobre", "entre", "desde", "hasta", "muy", "este", "esta",
    "estos", "estas", "todo", "toda", "todos", "todas", "otro", "otra", "otros",
    "ser", "estar", "tener", "hacer", "poder", "debe", "debera", "sera",
    "experiencia", "conocimiento", "conocimientos", "manejo", "capacidad",
    "habilidad", "habilidades", "nivel", "niveles", "area", "areas", "trabajo",
    "puesto", "empresa", "ano", "anos", "minimo", "minima", "maximo",
    "deseable", "deseables", "requisito", "requisitos", "afines", "similar",
    "similares", "previa", "previo", "excluyente",
    "buen", "buena", "solido", "solida", "fuerte", "activa", "activo",
    # Inglés: la oportunidad se extrae SIEMPRE en inglés (Fase 2b) y el CV
    # sale traducido (Fase 2c), así que sin estas los requisitos quedan
    # llenos de palabras que están en todos lados y no discriminan nada.
    "and", "the", "for", "with", "from", "that", "this", "these", "those",
    "are", "was", "were", "has", "have", "had", "will", "would", "can",
    "experience", "experienced", "knowledge", "ability", "abilities",
    "skill", "skills", "proficiency", "proficient", "understanding",
    "years", "year", "months", "month", "level", "strong", "good", "solid",
    "excellent", "required", "requirement", "requirements", "desirable",
    "preferred", "preferably", "plus", "advantage", "minimum", "least",
    "related", "relevant", "similar", "such", "including", "include",
    "work", "working", "role", "position", "job", "company", "team", "area",
    "using", "use", "based", "management", "support", "other", "any", "all",
    "candidate", "must", "should", "able", "field", "career", "background",
}

# Sufijos ordenados de más largo a más corto: se corta el primero que aplique.
_SUFIJOS = (
    "aciones", "iciones", "amientos", "imientos", "amiento", "imiento",
    "aciones", "acion", "icion", "ciones", "cion", "sion", "mente",
    "adores", "idores", "ancia", "encia", "antes", "entes",
    "ador", "idor", "ante", "ente", "able", "ible", "idad", "ivos", "ivas",
    "ando", "endo", "ados", "idos", "adas", "idas", "ado", "ido", "ada", "ida",
    "ar", "er", "ir", "os", "as", "es", "s",
)
_MIN_RAIZ = 4


def sin_tildes(texto: str) -> str:
    desc = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in desc if not unicodedata.combining(c))


def raiz(palabra: str) -> str:
    """Corta el sufijo más largo que deje una raíz razonable.

    "redactar" -> "redact", "redaccion" -> "redacc"... no coinciden, así que
    además se recorta a un prefijo común de longitud fija. Es tosco pero
    empareja las familias de palabras que importan en un CV.
    """
    p = sin_tildes(palabra)
    if any(c.isdigit() for c in p):  # b2b, a11y, office365: no se tocan
        return p
    for suf in _SUFIJOS:
        if p.endswith(suf) and len(p) - len(suf) >= _MIN_RAIZ:
            p = p[: -len(suf)]
            break
    # "redact" vs "redacc" -> ambos a "redac". Cortar a 5 empareja las
    # familias sin fusionar palabras que no tienen nada que ver.
    return p[:5] if len(p) > 5 else p


def tokens(texto: str) -> set[str]:
    """Raíces con contenido. Los tokens con dígitos (B2, B2B, Excel365) se
    conservan enteros: suelen ser justo lo que discrimina."""
    crudos = re.findall(r"[a-z0-9][a-z0-9+#.]*", sin_tildes(texto))
    salida: set[str] = set()
    for t in crudos:
        t = t.strip(".")
        if not t or t in VACIAS:
            continue
        tiene_digito = any(c.isdigit() for c in t)
        # Tokens de 1-2 letras sin dígitos no aportan; con dígitos sí (B2).
        if len(t) < 3 and not tiene_digito:
            continue
        salida.add(t if tiene_digito else raiz(t))
    return salida - {""}


def cobertura(tokens_requisito: set[str], texto: str) -> float:
    """Proporción simple de las raíces del requisito presentes en el texto."""
    if not tokens_requisito:
        return 0.0
    del_texto = tokens(texto)
    presentes = sum(1 for t in tokens_requisito if t in del_texto)
    return presentes / len(tokens_requisito)


def idf(documentos: list[str]) -> dict[str, float]:
    """Peso por rareza de cada raíz sobre el corpus de la corrida.

    Sin esto, "campañas" pesa igual que "B2B" en el requisito "campañas B2B",
    y un CV que menciona campañas cualquiera cubre medio requisito. Pero
    "campañas" aparece en todo el corpus y "B2B" en casi ningún lado: es el
    término raro el que decide si la persona tiene o no lo que se pide.
    """
    n = len(documentos) or 1
    df: dict[str, int] = {}
    for doc in documentos:
        for t in tokens(doc):
            df[t] = df.get(t, 0) + 1
    # Suavizado +1 para que un término ausente del corpus no dé infinito, y
    # +1 final para que ningún peso quede en cero.
    import math

    return {t: math.log(n / (1 + d)) + 1.0 for t, d in df.items()}


def cobertura_ponderada(
    tokens_requisito: set[str], texto: str, pesos: dict[str, float],
    *, peso_desconocido: float = 2.0,
) -> float:
    """Cobertura donde cada raíz pesa según su rareza.

    Una raíz que no está en el corpus (ni en el CV ni en otros requisitos) es
    lo más discriminante que hay: se le da un peso alto para que su ausencia
    hunda la cobertura.
    """
    if not tokens_requisito:
        return 0.0
    del_texto = tokens(texto)
    total = 0.0
    presente = 0.0
    for t in tokens_requisito:
        w = pesos.get(t, peso_desconocido)
        total += w
        if t in del_texto:
            presente += w
    return presente / total if total else 0.0
