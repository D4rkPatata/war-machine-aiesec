"""Logging por fase.

Cada corrida tiene un id corto que aparece en todas sus líneas, para poder
seguir una ejecución completa en los logs de Vercel aunque haya varias en
paralelo. El validador anti-alucinación es lo que más se debuggea, así que
loguear por fase no es opcional.

    [a3f9c1] [FASE-4] generacion ok | intento=1 experiencias=3 logros=7
"""

from __future__ import annotations

import logging
import sys
import uuid

from .config import get_settings

_FORMATO = "%(asctime)s %(levelname)-7s [%(corrida)s] %(message)s"
_configurado = False


class _FiltroCorrida(logging.Filter):
    """Evita el KeyError si algo loguea sin pasar por LoggerCorrida."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "corrida"):
            record.corrida = "------"
        return True


def configurar() -> None:
    global _configurado
    if _configurado:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(_FORMATO, datefmt="%H:%M:%S"))
    handler.addFilter(_FiltroCorrida())

    raiz = logging.getLogger("wm")
    raiz.setLevel(get_settings().log_level.upper())
    raiz.handlers = [handler]
    raiz.propagate = False

    # google-genai loguea cada request y avisa por AFC en cada llamada; es
    # ruido que tapa los logs de fase, que son los que sirven para debuggear.
    logging.getLogger("google_genai").setLevel(logging.ERROR)
    _configurado = True


def nuevo_id() -> str:
    return uuid.uuid4().hex[:6]


class LoggerCorrida(logging.LoggerAdapter):
    """Logger atado a una corrida, con un helper para loguear por fase."""

    def __init__(self, corrida_id: str):
        configurar()
        super().__init__(logging.getLogger("wm"), {"corrida": corrida_id})
        self.corrida_id = corrida_id

    def process(self, msg, kwargs):
        kwargs.setdefault("extra", {})["corrida"] = self.corrida_id
        return msg, kwargs

    def fase(self, n: int | str, msg: str, **datos) -> None:
        extra = " | " + " ".join(f"{k}={v}" for k, v in datos.items()) if datos else ""
        self.info(f"[FASE-{n}] {msg}{extra}")

    def fase_error(self, n: int | str, msg: str, **datos) -> None:
        extra = " | " + " ".join(f"{k}={v}" for k, v in datos.items()) if datos else ""
        self.error(f"[FASE-{n}] {msg}{extra}")


def logger_corrida(corrida_id: str | None = None) -> LoggerCorrida:
    return LoggerCorrida(corrida_id or nuevo_id())
