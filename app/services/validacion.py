"""Fase 5 — validador anti-alucinación en dos capas.

CAPA 1 (código, sin LLM): entidades duras. Números, siglas y nombres propios
compuestos del texto generado tienen que aparecer literalmente en el CV
fuente. Es barata, determinística y no se puede "convencer" de nada. Ataca el
modo de falla más grave y más común: métricas inventadas.

CAPA 2 (LLM juez): afirmaciones semánticas. Detecta lo que la capa 1 no ve —
"liderar" donde el original decía "participar", "campañas B2B" donde solo
decía "campañas".

Las dos son necesarias: la capa 1 tiene alta precisión y baja cobertura, la
capa 2 al revés.
"""

from __future__ import annotations

import re
import unicodedata

from ..logging_conf import LoggerCorrida
from ..prompts import validacion as p
from ..schemas.cv import CVExtraido
from ..schemas.generacion import CVGenerado
from ..schemas.validacion import (
    EntidadNoSoportada,
    ResultadoCapa1,
    ResultadoValidacion,
    VeredictoJuez,
)
from . import gemini

# Números sueltos. El lookaround evita partir tokens alfanuméricos: el "2"
# de "B2B" no es una métrica, es parte de una sigla y lo agarra _RE_SIGLA.
_RE_NUMERO = re.compile(r"(?<![A-Za-z0-9])\d+(?:[.,]\d+)*(?![A-Za-z0-9])")
# Siglas de 2 a 6 caracteres que empiezan y terminan en mayúscula, con dígitos
# permitidos en el medio: SEO, CRM, KPI, RRSS, B2B, A11Y.
_RE_SIGLA = re.compile(r"\b[A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ0-9]{0,4}[A-ZÁÉÍÓÚÑ]\b")
# Nombres propios compuestos: 2+ palabras capitalizadas seguidas
# (Power BI, Google Analytics, Rímac Seguros).
_RE_PROPIO_COMPUESTO = re.compile(
    r"\b[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ.&+-]*(?:\s+[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ.&+-]*)+"
)

# Siglas que son palabras corrientes en español o parte de la maquetación,
# no entidades verificables.
_SIGLAS_IGNORADAS = {"CV", "ONG", "IA", "TI", "RRHH", "SA", "SAC", "SRL", "EIRL"}


def _normalizar(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in sin_tildes if not unicodedata.combining(c))


def _corpus(cv: CVExtraido) -> str:
    """Todo el texto verificable del CV fuente, normalizado y en un solo
    string, para poder preguntar «¿esto existe en el original?»."""
    piezas: list[str] = list(cv.texto_por_ruta().values())
    for x in cv.experiencia_laboral:
        piezas += [x.empresa, x.cargo, x.fecha_inicio or "", x.fecha_fin or ""]
    for e in cv.educacion:
        piezas += [e.institucion, e.titulo, e.fecha_inicio or "", e.fecha_fin or ""]
    for v in cv.voluntariados:
        piezas += [v.organizacion, v.rol, v.fecha or ""]
    piezas += cv.conocimientos
    piezas += cv.soft_skills_mencionadas + cv.hard_skills_mencionadas
    piezas += [i.idioma + " " + i.nivel for i in cv.idiomas]
    if cv.perfil_emprendedor.detalle:
        piezas.append(cv.perfil_emprendedor.detalle)
    if cv.perfil_aiesecer.detalle:
        piezas.append(cv.perfil_aiesecer.detalle)
    return _normalizar(" \n ".join(piezas))


def _deduplicar(hallazgos: list[EntidadNoSoportada]) -> list[EntidadNoSoportada]:
    """Quita hallazgos contenidos en otro de la misma ubicación.

    "Power BI" y "BI" son la misma alucinación detectada por dos reglas; el
    feedback al modelo tiene que decirlo una vez, con el término completo.
    """
    unicos: list[EntidadNoSoportada] = []
    for h in sorted(hallazgos, key=lambda x: -len(x.valor)):
        redundante = any(
            o.ubicacion == h.ubicacion and h.valor in o.valor for o in unicos
        )
        if not redundante:
            unicos.append(h)
    return unicos


def capa1(generado: CVGenerado, cv: CVExtraido, *, log: LoggerCorrida) -> ResultadoCapa1:
    """Chequeo determinístico de entidades duras.

    Nota de diseño: se marcan solo casos de ALTA PRECISIÓN (números, siglas,
    nombres propios compuestos). Las palabras capitalizadas sueltas se dejan
    pasar a propósito: distinguir "Coordinar" al inicio de un bullet de un
    nombre propio real necesitaría un diccionario, y un falso positivo cuesta
    un reintento completo del pipeline. Eso lo cubre la capa 2.
    """
    corpus = _corpus(cv)
    hallazgos: list[EntidadNoSoportada] = []

    for ubicacion, texto in generado.textos_generados().items():
        if not texto:
            continue

        for m in _RE_NUMERO.finditer(texto):
            crudo = m.group(0)
            solo_digitos = re.sub(r"[.,]", "", crudo)
            # Se busca tanto con separadores como sin ellos: el CV puede decir
            # "150.000" y el reescrito "150000".
            if crudo.lower() in corpus or solo_digitos in re.sub(r"[.,]", "", corpus):
                continue
            hallazgos.append(
                EntidadNoSoportada(valor=crudo, tipo="numero", ubicacion=ubicacion)
            )

        for m in _RE_SIGLA.finditer(texto):
            sigla = m.group(0)
            if sigla in _SIGLAS_IGNORADAS or _normalizar(sigla) in corpus:
                continue
            hallazgos.append(
                EntidadNoSoportada(valor=sigla, tipo="tecnologia", ubicacion=ubicacion)
            )

        for m in _RE_PROPIO_COMPUESTO.finditer(texto):
            # El patrón admite el punto dentro del token (Draw.io, U.S.), y
            # eso hace que un punto y seguido pegue dos frases:
            # "...in Corporate Finance. Experienced in..." se leía como un
            # nombre propio inexistente. Se corta en el primer punto seguido
            # de espacio, que nunca está dentro de un nombre real.
            propio = re.split(r"\.\s", m.group(0))[0].strip(" .")
            if len(propio.split()) < 2:
                continue
            # Un compuesto que arranca la frase suele ser "Coordinar Campañas":
            # verbo + sustantivo, no un nombre propio.
            if m.start() == 0 or texto[max(0, m.start() - 2) : m.start()].strip() in (
                ".", "•", "", ":",
            ):
                continue
            if _normalizar(propio) in corpus:
                continue
            hallazgos.append(
                EntidadNoSoportada(valor=propio, tipo="empresa", ubicacion=ubicacion)
            )

    hallazgos = _deduplicar(hallazgos)

    aprobado = not hallazgos
    if aprobado:
        log.fase("5.1", "capa determinística OK")
    else:
        log.fase_error(
            "5.1",
            "entidades no soportadas",
            total=len(hallazgos),
            ejemplos=" ; ".join(f"{h.ubicacion}:{h.valor}" for h in hallazgos[:4]),
        )
    return ResultadoCapa1(aprobado=aprobado, entidades_no_soportadas=hallazgos)


# El juez, pese a tenerlo prohibido en el prompt, a veces reporta OMISIONES:
# "el resumen no menciona la universidad X", "falta detallar la herramienta Y".
# Un CV adaptado recorta a propósito, así que omitir nunca es una alucinación.
# Dejar pasar estos hallazgos cuesta un reintento completo del pipeline y
# empuja a la Fase 4 a volver a meter lo que había sacado bien.
_RE_OMISION = re.compile(
    r"\b(omit\w*|no\s+(se\s+)?(menciona|incluye|detalla|especifica|aparece\s+la)"
    r"|falta\s+(mencionar|incluir|detallar|agregar|la\s+menci)"
    r"|se\s+(omite|perdi[oó]|dej[oó]\s+(de\s+lado|afuera|fuera))"
    r"|no\s+figura|deber[ií]a\s+(mencionar|incluir))",
    re.IGNORECASE,
)


async def capa2(
    generado: CVGenerado, cv: CVExtraido, *, log: LoggerCorrida
) -> VeredictoJuez:
    veredicto = await gemini.generar_json(
        schema=VeredictoJuez,
        system=p.SYSTEM,
        partes=[p.prompt(cv, generado)],
        log=log,
        etiqueta="5.2-juez",
        temperatura=0.0,
    )

    reales, omisiones = [], 0
    for a in veredicto.afirmaciones_no_soportadas:
        if _RE_OMISION.search(a.motivo):
            omisiones += 1
            continue
        reales.append(a)
    if omisiones:
        log.fase("5.2", "se descartaron hallazgos de omisión del juez", total=omisiones)
    veredicto.afirmaciones_no_soportadas = reales

    # El modelo a veces devuelve aprobado=true con la lista llena. Manda la
    # lista: es el dato concreto.
    veredicto.aprobado = not veredicto.afirmaciones_no_soportadas

    if veredicto.aprobado:
        log.fase("5.2", "juez OK")
    else:
        log.fase_error(
            "5.2",
            "afirmaciones no soportadas",
            total=len(veredicto.afirmaciones_no_soportadas),
            ejemplos=" ; ".join(
                a.ubicacion for a in veredicto.afirmaciones_no_soportadas[:4]
            ),
        )
    return veredicto


async def validar(
    generado: CVGenerado, cv: CVExtraido, *, log: LoggerCorrida, intento: int
) -> ResultadoValidacion:
    r1 = capa1(generado, cv, log=log)
    r2 = await capa2(generado, cv, log=log)

    resultado = ResultadoValidacion(
        aprobado=r1.aprobado and r2.aprobado,
        intentos=intento,
        capa1=r1,
        capa2=r2,
    )
    if not resultado.aprobado:
        resultado.feedback_para_reintento = "\n".join(
            f"- {linea}" for linea in resultado.resumen_problemas()
        )
    return resultado
