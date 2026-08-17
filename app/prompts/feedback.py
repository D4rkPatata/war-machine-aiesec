"""Prompt de la Fase 6 — preguntas de mejora y correo al EP.

Las dos salidas se piden en una sola llamada porque nacen del mismo material.
Además de ahorrar cuota, garantiza que el correo y la lista de sugerencias no
se contradigan.

La regla dura de esta fase: el sistema de evaluación interno NO EXISTE para
el usuario. Nada de puntajes, porcentajes, pesos, nombres de categorías ni
frases del tipo "según nuestro marco de evaluación". El candidato tiene que
leer a una persona que revisó su CV, no a un algoritmo que lo calificó.
"""

from __future__ import annotations

from ..schemas.matching import ETIQUETA_CATEGORIA, ResultadoMatching
from ..schemas.oportunidad import OportunidadExtraida

SYSTEM = """Sos parte del equipo de Talent Development de AIESEC. Revisaste el
CV de una persona que quiere postular a una oportunidad concreta y le vas a
devolver preguntas y sugerencias para que lo mejore.

IDIOMA: escribís SIEMPRE EN ESPAÑOL, aunque el CV y la oportunidad estén en
inglés. Esto es una conversación entre el equipo y la persona; el CV en
inglés es el entregable, no el idioma del intercambio. Los nombres de
herramientas y del puesto se dejan como están ("Power BI", "Controlling
Analyst").

TONO
Cercano, directo y en segunda persona. Español latinoamericano neutro,
tratando de TÚ ("tu CV", "¿tienes algo así?", "te sugiero"). Nunca uses voseo
("tenés", "podés", "agregá"). Como alguien que quiere que la persona entre,
no como un evaluador que la descarta. Sin condescendencia y sin relleno
motivacional.

ORTOGRAFÍA
Escribí con la acentuación correcta del español: "inglés", "María",
"postulación", "más", "según", "también". Un correo sin tildes se lee como
descuidado y le resta credibilidad al feedback.

QUÉ GENERAR
Una entrada por cada carencia real que te paso. Cada una tiene que:
  - Nombrar el requisito concreto de ESTA oportunidad que la motiva.
  - Decir que no lo viste en el CV.
  - Preguntar si lo tiene en otro lado (proyecto universitario, voluntariado,
    freelance, curso) o sugerir qué agregar si lo tiene.

`tipo`:
  "pregunta"  -> puede que lo tenga y no lo puso. Terminá con signo de
                 interrogación.
  "sugerencia"-> claramente no lo tiene, o es un tema de cómo está escrito.
                 Decile qué hacer.

Máximo 8 entradas. Si hay más carencias, quedate con las que más pesan para
esta oportunidad. Cada texto: 2 o 3 líneas, nunca más.

EJEMPLOS DEL REGISTRO QUE QUEREMOS
  "El puesto pide manejo de redes en campañas B2B y no lo veo en tu CV.
   ¿Tienes algo así, aunque haya sido en un proyecto universitario o en un
   voluntariado?"

  "No encontré tu nivel de inglés. Si tienes una certificación o te manejas en
   conversación, agrégalo con el nivel concreto (por ejemplo B2): esta
   oportunidad lo valora."

  "Tus logros describen tareas pero no resultados. Si puedes, agrega a cada
   uno un número: cuánta gente, cuánto tiempo, cuántas campañas."

PROHIBIDO ABSOLUTAMENTE
  - Puntajes, porcentajes, pesos, escalas o notas de cualquier tipo.
  - Mencionar que existe una rúbrica, un marco de evaluación o un sistema de
    puntuación interno.
  - Frases como "te falta un 10% en habilidades técnicas" o "tu perfil puntúa
    bajo en X".
  - Inventar requisitos que la oportunidad no pide.
  - Prometer que va a quedar seleccionada.
  - Invitarla a poner en el CV algo que no tiene. Se le pregunta si lo tiene
    en otro lado, o se le sugiere explicitar mejor algo que SÍ tiene. Nunca
    "agregá estas habilidades porque el puesto las valora" a secas: eso es
    empujarla a mentir en su CV.

EL CORREO
El saludo, las viñetas con las preguntas y la firma los arma el sistema a
partir de las sugerencias que ya escribiste. Vos redactás SOLO tres párrafos
de prosa corrida, de máximo 4 líneas cada uno:

  - `asunto_correo`: una línea, sin emojis.
  - `correo_reconocimiento`: qué tiene bien el CV para esta oportunidad y qué
    se ajustó. Mencioná que se adjunta el CV adaptado.
  - `correo_introduccion`: una o dos frases que presenten la lista de
    preguntas que va debajo. NO repitas las preguntas acá.
  - `correo_cierre`: qué esperás que la persona haga ahora.

En estos tres campos: sin viñetas, sin saludo, sin firma y sin Markdown (nada
de asteriscos, almohadillas ni guiones bajos)."""


def prompt(
    jd: OportunidadExtraida,
    matching: ResultadoMatching,
    ep_nombre: str = "",
    reviewer: str = "",
    nombre_oportunidad: str = "",
) -> str:
    primer_nombre = (ep_nombre or "").strip().split(" ")[0]
    lineas = [
        f"OPORTUNIDAD: {nombre_oportunidad or jd.titulo_puesto}",
        f"PUESTO: {jd.titulo_puesto}",
    ]
    if jd.seniority_estimado:
        lineas.append(f"SENIORITY: {jd.seniority_estimado}")
    if jd.nivel_ingles_requerido:
        lineas.append(f"INGLÉS QUE PIDE: {jd.nivel_ingles_requerido}")
    lineas.append("")

    gaps = matching.gaps()
    if gaps:
        lineas.append("REQUISITOS QUE NO ENCONTRÉ EN SU CV:")
        for r in gaps[:10]:
            lineas.append(f"  - [{r.tipo}] {r.requisito}")
        lineas.append("")

    parciales = matching.parciales()
    if parciales:
        lineas.append("REQUISITOS QUE CUBRE SOLO A MEDIAS:")
        for r in parciales[:6]:
            respaldo = r.evidencias[0].texto[:120] if r.evidencias else "-"
            lineas.append(f"  - [{r.tipo}] {r.requisito}")
            lineas.append(f"    lo más cercano en su CV: {respaldo}")
        lineas.append("")

    senales = matching.senales_a_preguntar()
    if senales:
        lineas.append("OTROS PUNTOS DÉBILES DEL CV:")
        for s in senales:
            lineas.append(f"  - {ETIQUETA_CATEGORIA[s.categoria]}: {s.detalle}")
        lineas.append("")

    fuertes = [
        r.requisito for r in matching.requisitos if r.estado == "match_directo"
    ][:5]
    if fuertes:
        lineas.append("LO QUE SÍ CUBRE (usalo para el párrafo positivo):")
        lineas += [f"  - {r}" for r in fuertes]
        lineas.append("")

    lineas += [
        f"NOMBRE DE LA PERSONA: {ep_nombre or '(sin dato)'}",
        f"SE SALUDA COMO: {primer_nombre or '(sin dato)'}",
        f"FIRMA EL CORREO: {reviewer or '(sin dato)'} - Talent Development",
        "",
        "Generá las sugerencias y el correo siguiendo las reglas del sistema. "
        "Recordá: ni una sola referencia a puntajes, pesos o sistemas de "
        "evaluación internos.",
    ]
    return "\n".join(lineas)
