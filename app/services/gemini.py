"""Cliente único de Gemini: structured output, embeddings, backoff y cuota.

Todo el pipeline pasa por acá. Motivos:
  - Un solo modelo de generación para todas las fases, así el consumo no se
    reparte entre cuotas distintas (`gemini-3.1-flash-lite`: 15 RPM /
    250K TPM / 500 RPD en este proyecto).
  - El manejo de 429 tiene que ser uniforme: si se agota la cuota, el usuario
    tiene que ver un mensaje claro en español, no un stacktrace.
  - Los reintentos por error de red no deben confundirse con los reintentos
    del validador anti-alucinación (Fase 5), que son otra cosa.
"""

from __future__ import annotations

import asyncio
import random
from typing import TypeVar

import httpx
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from ..config import get_settings
from ..logging_conf import LoggerCorrida

T = TypeVar("T", bound=BaseModel)


class ErrorGemini(Exception):
    """Error de Gemini ya traducido a algo que se le puede mostrar al usuario."""

    def __init__(self, mensaje: str, *, codigo: int = 502, reintentable: bool = False):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.codigo = codigo
        self.reintentable = reintentable


class CuotaAgotada(ErrorGemini):
    def __init__(self, mensaje: str | None = None):
        super().__init__(
            mensaje
            or (
                "Se agotó la cuota diaria de la API de Gemini. Volvé a intentar "
                "más tarde o revisá los límites del proyecto en Google AI Studio."
            ),
            codigo=429,
        )


_cliente: genai.Client | None = None


def cliente() -> genai.Client:
    global _cliente
    if _cliente is None:
        cfg = get_settings()
        if not cfg.gemini_api_key:
            raise ErrorGemini(
                "Falta configurar GEMINI_API_KEY en el servidor.", codigo=500
            )
        _cliente = genai.Client(
            api_key=cfg.gemini_api_key,
            http_options=types.HttpOptions(
                timeout=int(get_settings().timeout_gemini * 1000)
            ),
        )
    return _cliente


def _traducir(e: Exception) -> ErrorGemini:
    """Convierte un error del SDK en algo accionable para el usuario."""
    if isinstance(e, ErrorGemini):
        return e

    if isinstance(e, errors.ClientError):
        codigo = getattr(e, "code", None) or 400
        if codigo == 429:
            return CuotaAgotada()
        if codigo in (401, 403):
            return ErrorGemini(
                "La API key de Gemini es inválida o no tiene permisos.", codigo=500
            )
        if codigo == 400:
            return ErrorGemini(
                "Gemini rechazó la solicitud. Suele pasar cuando el CV es "
                "demasiado largo o el archivo está dañado.",
                codigo=400,
            )
        return ErrorGemini(f"Gemini devolvió un error {codigo}.", codigo=502)

    if isinstance(e, errors.ServerError):
        return ErrorGemini(
            "Gemini no está disponible en este momento. Intentá de nuevo en "
            "unos segundos.",
            codigo=502,
            reintentable=True,
        )

    # httpx.TimeoutException NO hereda de TimeoutError de Python: hereda de
    # httpx.TransportError. Sin esta rama, un timeout de lectura caía al
    # `except` genérico de abajo, y como `str(httpx.ReadTimeout())` es la
    # cadena vacía el usuario recibía "Error inesperado al comunicarse con
    # Gemini: " sin ninguna causa. Peor: no quedaba marcado como reintentable,
    # así que abortaba la corrida entera en vez de volver a intentar.
    if isinstance(e, (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException)):
        return ErrorGemini(
            "Gemini tardó demasiado en responder.", codigo=504, reintentable=True
        )

    # Cortes de conexión, DNS, TLS: todos transitorios.
    if isinstance(e, httpx.TransportError):
        return ErrorGemini(
            "Se cortó la conexión con Gemini. Intentá de nuevo.",
            codigo=502,
            reintentable=True,
        )

    # Nunca devolver un mensaje vacío: varias excepciones de red tienen str()
    # en blanco y dejan al usuario sin ninguna pista de qué pasó.
    detalle = str(e).strip() or type(e).__name__
    return ErrorGemini(
        f"Error inesperado al comunicarse con Gemini: {detalle}", codigo=502
    )


async def _con_reintentos(coro_fn, log: LoggerCorrida, etiqueta: str):
    """Backoff exponencial con jitter, solo para fallas transitorias.

    Un 429 NO se reintenta: si la cuota se agotó, insistir solo empeora las
    cosas y demora la respuesta al usuario.
    """
    cfg = get_settings()
    ultimo: ErrorGemini | None = None

    for intento in range(1, cfg.reintentos_red + 1):
        try:
            return await coro_fn()
        except Exception as e:  # noqa: BLE001 - se traduce abajo
            err = _traducir(e)
            ultimo = err
            if not err.reintentable or intento == cfg.reintentos_red:
                raise err from e
            espera = min(2 ** (intento - 1) + random.uniform(0, 0.5), 8.0)
            log.warning(
                f"{etiqueta}: falla transitoria ({err.mensaje}). "
                f"Reintento {intento}/{cfg.reintentos_red - 1} en {espera:.1f}s"
            )
            await asyncio.sleep(espera)

    raise ultimo or ErrorGemini("Falla desconocida al llamar a Gemini.")


async def generar_json(
    *,
    schema: type[T],
    system: str,
    partes: list,
    log: LoggerCorrida,
    etiqueta: str,
    temperatura: float = 0.2,
    max_tokens: int | None = None,
) -> T:
    """Una llamada con salida JSON validada contra un schema Pydantic.

    `partes` es una lista de str o types.Part, lo que permite mandar el PDF
    crudo cuando el texto no se pudo extraer.
    """
    cfg = get_settings()
    config = types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        response_schema=schema,
        temperature=temperatura,
        max_output_tokens=max_tokens,
    )

    async def _llamar():
        return await cliente().aio.models.generate_content(
            model=cfg.gemini_model, contents=partes, config=config
        )

    resp = await _con_reintentos(_llamar, log, etiqueta)

    uso = getattr(resp, "usage_metadata", None)
    if uso:
        log.debug(
            f"{etiqueta}: tokens in={uso.prompt_token_count} "
            f"out={uso.candidates_token_count}"
        )

    # `parsed` puede venir None si el modelo cortó por longitud o devolvió algo
    # que no valida. En ese caso se reintenta el parseo a mano sobre el texto
    # para dar un error específico en vez de un AttributeError.
    parsed = getattr(resp, "parsed", None)
    if isinstance(parsed, schema):
        return parsed

    crudo = (getattr(resp, "text", None) or "").strip()
    if not crudo:
        raise ErrorGemini(
            f"Gemini no devolvió contenido en {etiqueta}. "
            "Puede haber cortado por longitud o por filtros de seguridad.",
            codigo=502,
        )
    try:
        return schema.model_validate_json(crudo)
    except ValidationError as e:
        log.fase_error(etiqueta, f"JSON inválido: {e.error_count()} errores")
        raise ErrorGemini(
            f"Gemini devolvió un JSON que no respeta el formato esperado en "
            f"{etiqueta}.",
            codigo=502,
        ) from e


async def generar_texto(
    *, system: str, prompt: str, log: LoggerCorrida, etiqueta: str,
    temperatura: float = 0.4,
) -> str:
    cfg = get_settings()

    async def _llamar():
        return await cliente().aio.models.generate_content(
            model=cfg.gemini_model,
            contents=[prompt],
            config=types.GenerateContentConfig(
                system_instruction=system, temperature=temperatura
            ),
        )

    resp = await _con_reintentos(_llamar, log, etiqueta)
    return (getattr(resp, "text", None) or "").strip()


async def embeddings(
    textos: list[str], *, log: LoggerCorrida, tarea: str = "SEMANTIC_SIMILARITY"
) -> list[list[float]]:
    """Embeddings normalizados, en lotes.

    Usa la cuota de embeddings, que es independiente de la de generación: la
    Fase 3 no le come llamadas al resto del pipeline.
    """
    if not textos:
        return []

    cfg = get_settings()
    salida: list[list[float]] = []

    for i in range(0, len(textos), cfg.embed_batch):
        lote = textos[i : i + cfg.embed_batch]

        async def _llamar(lote=lote):
            return await cliente().aio.models.embed_content(
                model=cfg.gemini_embed_model,
                contents=lote,
                config=types.EmbedContentConfig(
                    task_type=tarea, output_dimensionality=cfg.embed_dim
                ),
            )

        resp = await _con_reintentos(_llamar, log, "embeddings")
        salida.extend(_normalizar(e.values) for e in (resp.embeddings or []))

    if len(salida) != len(textos):
        raise ErrorGemini(
            "Gemini devolvió menos embeddings de los pedidos.", codigo=502
        )
    return salida


def _normalizar(v: list[float]) -> list[float]:
    """Los vectores truncados a menos de 3072 dims no vienen normalizados, así
    que se normalizan siempre y el coseno queda en un simple producto punto."""
    norma = sum(x * x for x in v) ** 0.5
    return [x / norma for x in v] if norma else list(v)


def coseno(a: list[float], b: list[float]) -> float:
    """Producto punto sobre vectores ya normalizados. Sin numpy: cada MB
    cuenta en el bundle serverless de Vercel."""
    return sum(x * y for x, y in zip(a, b))
