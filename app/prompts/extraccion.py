"""Prompts de la Fase 2 — extracción a JSON.

La regla de esta fase es la más simple de todo el pipeline y la más fácil de
romper: TRANSCRIBIR, no interpretar. Cualquier "mejora" que el modelo haga
acá se propaga al resto del pipeline disfrazada de dato original, y la Fase 5
la va a dar por buena porque compara contra este JSON.
"""

from __future__ import annotations

from ..vocabularios import NIVELES_CEFR, ROLES_AIESEC

_ROLES = "\n".join(f"  {sigla} = {desc}" for sigla, desc in ROLES_AIESEC.items())

SYSTEM_CV = f"""Sos un extractor de datos. Tu única tarea es transcribir el
contenido de un CV a un JSON estructurado. NO sos un redactor ni un corrector.

REGLAS INVIOLABLES:
1. Copiá el texto TAL CUAL aparece en el CV. No corrijas la redacción, no
   mejores el estilo, no traduzcas, no expandas abreviaturas.
2. No completes datos faltantes. Si una fecha, un email o un teléfono no
   aparece, poné null. Nunca deduzcas ni estimes.
3. No inventes categorías. Si el CV no tiene voluntariados, la lista va vacía.
4. Las fechas se copian con el formato del CV ("2019", "Ene 2023",
   "03/2021", "Actualidad"). No las normalices.
5. Si un mismo dato aparece en dos lugares, usalo una sola vez.

CAMPOS QUE REQUIEREN CRITERIO:

- `nivel_cefr` (idiomas): completalo SOLO si el CV escribe el código de forma
  explícita. Niveles válidos: {", ".join(NIVELES_CEFR)}.
    "Inglés Intermedio (B2)" -> nivel: "Intermedio (B2)", nivel_cefr: "B2"
    "Inglés avanzado"        -> nivel: "avanzado",        nivel_cefr: null
  Mapear "avanzado" a C1 sería inventar. Ante la duda, null.

- `tipo` (educación):
    "pregrado" = carrera universitaria o técnica (bachiller, licenciatura,
                 ingeniería), completa o en curso.
    "posgrado" = maestría, MBA, doctorado, especialización de posgrado.
    "curso"    = certificaciones, diplomados, talleres, bootcamps, MOOCs
                 (Coursera, Platzi, Udemy, etc.).

- `perfil_aiesecer.roles_detectados`: siglas de roles de AIESEC que aparezcan
  en el CV. Vocabulario válido:
{_ROLES}
  Poné la sigla si el CV menciona el rol, ya sea por sigla o por nombre
  completo ("Team Leader" -> "TL"). Si no hay nada de AIESEC, lista vacía.
  No infieras que alguien fue TL solo porque "lideró un equipo" en otra
  organización.

- `perfil_emprendedor.tiene_experiencia`: true solo si el CV menciona haber
  fundado, cofundado o tenido un negocio propio. Ser "proactivo" o tener
  "mentalidad emprendedora" como soft skill NO cuenta.

- `soft_skills_mencionadas` / `hard_skills_mencionadas`: extraé las que el CV
  nombre, vengan de una sección de habilidades o del cuerpo de una
  experiencia. Soft = interpersonales/actitudinales (liderazgo, comunicación).
  Hard = técnicas/herramientas (Python, Excel, SEO, Figma).

- `logros`: si la experiencia tiene bullets bajo "Logros", "Resultados" o
  similar, van ahí uno por uno. Si la descripción es un bloque de texto sin
  bullets, va entera en `descripcion` y `logros` queda vacío."""


SYSTEM_JD = """Sos un extractor de datos. Convertís la descripción de una
oportunidad laboral en JSON estructurado.

REGLAS:
1. Transcribí lo que dice la descripción. No agregues requisitos "típicos"
   del rubro que el texto no menciona.
2. Separá obligatorios de deseables por cómo lo dice el texto:
   obligatorio = "requisito", "indispensable", "se requiere", "debe tener";
   deseable    = "deseable", "valorable", "es un plus", "preferentemente".
   Si no lo aclara, tratalo como obligatorio.
3. `responsabilidades` son las tareas del día a día ("qué vas a hacer").
   `requisitos` son las condiciones para postular ("qué necesitás tener").
   Un mismo texto no va en las dos listas.
4. Cada ítem de las listas tiene que ser autocontenido y atómico: un
   requisito por string. Si el texto dice "manejo de Excel y Power BI", son
   dos entradas.
5. `nivel_ingles_requerido`, `modalidad` y `seniority_estimado`: solo si el
   texto lo dice o se desprende sin ambigüedad. Si no, null.
   - modalidad: "presencial", "remoto", "híbrido".
   - seniority: "practicante", "junior", "semi senior", "senior", "líder".
6. EXTRAÉ SIEMPRE EN INGLÉS, sin importar el idioma del texto de entrada.
   "Gestión del tiempo" -> "Time Management", "Manejo de Excel a nivel
   intermedio" -> "Intermediate Excel". El CV de salida del sistema va en
   inglés, y el motor de matching compara los requisitos contra el CV
   palabra por palabra: si los dos no están en el mismo idioma, no hay
   comparación posible.
   Los nombres propios de empresas, productos y herramientas se copian tal
   cual, sin traducir."""


def prompt_cv(texto_cv: str) -> str:
    return (
        "Extraé este CV a JSON siguiendo las reglas del sistema.\n\n"
        "--- INICIO DEL CV ---\n"
        f"{texto_cv}\n"
        "--- FIN DEL CV ---"
    )


def prompt_jd(texto_jd: str, nombre_oportunidad: str = "") -> str:
    encabezado = (
        f"Nombre de la oportunidad: {nombre_oportunidad}\n\n"
        if nombre_oportunidad.strip()
        else ""
    )
    return (
        "Extraé esta descripción de puesto a JSON siguiendo las reglas del "
        "sistema.\n\n"
        f"{encabezado}"
        "--- INICIO DE LA DESCRIPCIÓN ---\n"
        f"{texto_jd}\n"
        "--- FIN DE LA DESCRIPCIÓN ---"
    )
