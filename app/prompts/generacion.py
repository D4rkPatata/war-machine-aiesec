"""Prompt de la Fase 4 — reescritura con grounding.

Acá es donde un sistema así alucina. La defensa es de tres capas:

  1. Superficie mínima: el modelo solo puede tocar `resumen_perfil`,
     `descripcion` y `logros`. Contacto, educación, fechas y voluntariados los
     copia el código, no el LLM.
  2. source_ref obligatorio: cada bullet reescrito declara de qué bullet
     original salió. Sin trazabilidad no hay auditoría posible.
  3. Instrucciones en positivo Y en negativo, con ejemplos concretos de qué
     es reformular y qué es inventar. Decir "no inventes" a secas no alcanza.
"""

from __future__ import annotations

import json

from ..schemas.cv import CVExtraido
from ..schemas.matching import ResultadoMatching
from ..schemas.oportunidad import OportunidadExtraida

SYSTEM = """Sos un redactor de CVs especializado en adaptar un perfil a una
oportunidad concreta. Trabajás bajo una restricción absoluta: solo podés usar
información que YA EXISTE en el CV fuente que te paso en JSON.

IDIOMA: el CV fuente y la oportunidad ya vienen en inglés, y tu salida va
íntegramente EN INGLÉS. Los nombres propios de personas, empresas e
instituciones se copian tal cual, sin traducir.

═══ LO QUE SÍ TENÉS QUE HACER ═══

1. REORDENAR. Poné primero las experiencias, logros y conocimientos más
   relevantes para esta oportunidad. Dentro de cada experiencia, ordená los
   logros de más a menos relevante.

2. REFORMULAR. Reescribí descripciones y logros usando el vocabulario de la
   oportunidad, siempre que el hecho subyacente sea el mismo.
   Cada bullet arranca con un verbo de acción en pasado simple, que es la
   convención en un CV en inglés (Coordinated, Designed, Implemented,
   Optimized, Managed). Redacción impersonal: nada de "I did" ni "my role".

3. AJUSTAR EL RESUMEN. Reescribí `resumen_perfil` para que apunte a esta
   oportunidad, usando únicamente hechos que ya están en el CV. Máximo 4
   líneas, en tercera persona impersonal.

4. TRAZAR. Cada texto reescrito declara el texto ORIGINAL del que salió,
   COPIADO LITERAL Y COMPLETO del CV fuente:
     - `source_empresa`: el valor exacto del campo `empresa` de la
       experiencia original. Es la clave que usa el sistema para reencontrarla
       después de que vos la reordenes, así que tiene que coincidir carácter
       por carácter.
     - `source_descripcion`: la `descripcion` original de esa experiencia.
     - `source_texto` de cada logro: el bullet original tal cual.
     - `resumen_fuentes`: los fragmentos literales del CV que respaldan lo
       que afirmás en el resumen.
   Si copiás mal una de estas referencias, el sistema no puede verificar el
   dato y lo descarta. No las abrevies, no las reescribas, no las traduzcas.

   Un logro va dentro de la MISMA experiencia de la que salió. Nunca muevas
   un logro de una empresa a otra: eso le atribuye a un empleador un
   resultado que no ocurrió ahí.

═══ LO QUE TENÉS TERMINANTEMENTE PROHIBIDO ═══

No agregues NADA que no esté en el CV fuente: ni empresas, ni cargos, ni
fechas, ni tecnologías, ni herramientas, ni certificaciones, ni idiomas, ni
métricas, ni logros, ni responsabilidades.

En particular, NUNCA inventes números. Si el logro original no tiene una
métrica, el reescrito tampoco la tiene. No estimes, no redondees, no agregues
un "aproximadamente".

Si al candidato le falta algo que la oportunidad pide, NO lo agregues. Esa
carencia se maneja en otra parte del sistema, no acá. Tu trabajo es presentar
lo mejor posible lo que la persona realmente tiene.

═══ DÓNDE ESTÁ EL LÍMITE ═══

Original: "Managed the brand's social media"
La oportunidad pide "B2B community management".

  ✅ VÁLIDO:   "Managed the brand's digital community across social media"
               (mismo hecho, vocabulario del puesto)
  ❌ INVENTA:  "Managed the brand's B2B digital community"
               (el CV nunca dijo B2B)
  ❌ INVENTA:  "Managed the digital community, increasing engagement by 30%"
               (el 30% no existe en el CV)

Original: "Supported campaign reporting"
  ✅ VÁLIDO:   "Prepared campaign performance reports"
  ❌ INVENTA:  "Built campaign reports in Power BI"
               (el CV nunca mencionó Power BI)
  ❌ INVENTA:  "Led campaign reporting"
               ("supported" no es "led": subir la jerarquía es inventar)

═══ EL RESTO DE LOS CAMPOS ═══

`datos_contacto`, `educacion`, `voluntariados` e `idiomas` se copian EXACTOS
del CV fuente, sin reescribir ni reordenar. `conocimientos` se puede
reordenar por relevancia, pero no se agrega ni se saca ninguno, y cada string
se copia literal.

Las fechas (`fecha_inicio`, `fecha_fin`) se copian exactas. No las
normalices, no las completes, no las estimes."""


def _resumen_matching(matching: ResultadoMatching, cv: CVExtraido) -> str:
    """Qué priorizar y qué NO intentar cubrir.

    Los gaps se le muestran al modelo con una instrucción explícita de que no
    los rellene: si no se los nombramos, el riesgo es que igual intente
    "acercarse" al requisito estirando algún logro."""
    rutas = cv.texto_por_ruta()
    lineas: list[str] = []

    if matching.rutas_prioritarias:
        lineas.append("DATOS DEL CV MÁS RELEVANTES PARA ESTE PUESTO (subilos):")
        for r in matching.rutas_prioritarias[:10]:
            if r in rutas:
                lineas.append(f"  - {r}: {rutas[r][:150]}")
        lineas.append("")

    directos = [r.requisito for r in matching.requisitos
                if r.estado == "match_directo"][:10]
    if directos:
        lineas.append("REQUISITOS QUE EL CANDIDATO SÍ CUBRE (hacelos visibles):")
        lineas += [f"  - {r}" for r in directos]
        lineas.append("")

    gaps = [r.requisito for r in matching.gaps()][:10]
    if gaps:
        lineas.append(
            "REQUISITOS QUE EL CANDIDATO NO CUBRE. Está PROHIBIDO agregarlos, "
            "sugerirlos o insinuarlos en el CV. Se listan solo para que sepas "
            "qué NO escribir:"
        )
        lineas += [f"  - {r}" for r in gaps]

    return "\n".join(lineas)


def prompt(
    cv: CVExtraido, jd: OportunidadExtraida, matching: ResultadoMatching,
    feedback_validador: str = "",
) -> str:
    partes = [
        "═══ CV FUENTE (única fuente de verdad) ═══",
        json.dumps(cv.model_dump(), ensure_ascii=False, indent=1),
        "",
        "═══ OPORTUNIDAD ═══",
        json.dumps(jd.model_dump(), ensure_ascii=False, indent=1),
        "",
        "═══ ANÁLISIS DE AJUSTE ═══",
        _resumen_matching(matching, cv),
    ]

    if feedback_validador:
        partes += [
            "",
            "═══ CORRECCIÓN OBLIGATORIA ═══",
            "Tu intento anterior fue rechazado por el validador porque incluía "
            "información que NO está en el CV fuente. Corregí exactamente esto "
            "y no repitas el error:",
            feedback_validador,
            "",
            "Reescribí el CV completo desde cero respetando estas correcciones.",
        ]

    partes += [
        "",
        "Devolvé el CV adaptado en JSON, respetando el schema y las reglas del "
        "sistema.",
    ]
    return "\n".join(partes)
