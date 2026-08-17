"""Prueba end-to-end del pipeline, sin frontend.

Corre las 7 fases contra la API real y escribe todos los intermedios en
disco, que es lo que hace falta para debuggear el validador anti-alucinación:
si algo se inventa, se puede comparar cv.json contra generado.json.

Uso:
    python scripts/run_pipeline.py
    python scripts/run_pipeline.py --cv mi_cv.pdf --oportunidad puesto.txt
    python scripts/run_pipeline.py --solo-analisis      (no gasta las fases 4-7)

Consumo por corrida completa: ~6 llamadas de generación + 1 de embeddings.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

# La consola de Windows usa cp1252 y revienta con acentos y guiones largos.
for flujo in (sys.stdout, sys.stderr):
    if hasattr(flujo, "reconfigure"):
        flujo.reconfigure(encoding="utf-8", errors="replace")

from app.config import get_settings  # noqa: E402
from app.logging_conf import logger_corrida  # noqa: E402
from app.services import parsing, pipeline, render  # noqa: E402

SALIDA = RAIZ / "salida_prueba"


def _guardar_json(nombre: str, modelo) -> None:
    ruta = SALIDA / nombre
    datos = modelo.model_dump() if hasattr(modelo, "model_dump") else modelo
    ruta.write_text(
        json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"  -> {ruta.relative_to(RAIZ)}")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cv", default=str(RAIZ / "samples" / "cv_ejemplo.txt"))
    ap.add_argument(
        "--oportunidad", default=str(RAIZ / "samples" / "oportunidad_ejemplo.txt")
    )
    ap.add_argument("--nombre-oportunidad", default="Marketing & Communications Trainee")
    ap.add_argument("--ep-name", default="María Fernanda López Quispe")
    ap.add_argument("--reviewer", default="Daniel Pérez")
    ap.add_argument("--solo-analisis", action="store_true")
    args = ap.parse_args()

    if not get_settings().configurado:
        print("ERROR: falta GEMINI_API_KEY en el .env", file=sys.stderr)
        return 1

    ruta_cv = Path(args.cv)
    ruta_jd = Path(args.oportunidad)
    for r in (ruta_cv, ruta_jd):
        if not r.exists():
            print(f"ERROR: no existe {r}", file=sys.stderr)
            return 1

    SALIDA.mkdir(exist_ok=True)
    log = logger_corrida()
    t0 = time.perf_counter()

    # ── Fase 1 ───────────────────────────────────────────────────────────────
    if ruta_cv.suffix.lower() in (".pdf", ".docx"):
        crudo = parsing.parsear(ruta_cv.read_bytes(), ruta_cv.name, log=log)
    else:
        crudo = parsing.desde_texto(
            ruta_cv.read_text(encoding="utf-8"), log=log
        )
    (SALIDA / "1_cv_crudo.txt").write_text(crudo.texto, encoding="utf-8")

    # ── Fases 2 y 3 ──────────────────────────────────────────────────────────
    cv, jd, matching, avisos = await pipeline.analizar(
        crudo,
        ruta_jd.read_text(encoding="utf-8"),
        args.nombre_oportunidad,
        log=log,
    )
    print("\nIntermedios:")
    _guardar_json("2a_cv.json", cv)
    _guardar_json("2b_oportunidad.json", jd)
    _guardar_json("3_matching.json", matching)

    print("\n-- MATCHING --")
    for r in matching.requisitos:
        icono = {"match_directo": "OK  ", "match_parcial": "~~  ", "gap": "FALTA"}[
            r.estado
        ]
        print(f"  {icono} [{r.tipo[:12]:12s}] {r.requisito[:70]}")

    print("\n-- SENALES DE LA RUBRICA (uso interno) --")
    for s in matching.senales:
        marca = "?" if s.vale_preguntar else " "
        print(f" {marca} {s.categoria:24s} {s.estado:9s} {s.detalle[:60]}")

    if args.solo_analisis:
        print(f"\nSolo análisis. {time.perf_counter() - t0:.1f}s")
        return 0

    # ── Fases 4 a 7 ──────────────────────────────────────────────────────────
    (
        datos, nombre_archivo, faltantes, paquete, cuerpo_correo, validacion,
    ) = await pipeline.generar(
        cv, jd, matching, log=log,
        ep_nombre=args.ep_name, reviewer=args.reviewer,
        nombre_oportunidad=args.nombre_oportunidad,
    )

    ruta_docx = SALIDA / nombre_archivo
    ruta_docx.write_bytes(datos)
    _guardar_json("6_feedback.json", paquete)
    _guardar_json("5_validacion.json", validacion)

    print("\n-- VALIDACION ANTI-ALUCINACION --")
    print(f"  aprobado : {validacion.aprobado}")
    print(f"  intentos : {validacion.intentos}")
    for problema in validacion.resumen_problemas():
        print(f"  ! {problema}")

    print("\n-- SUGERENCIAS PARA EL CANDIDATO --")
    for s in paquete.sugerencias:
        print(f"  [{s.tipo}] {s.texto}")

    print("\n-- CORREO --")
    print(f"  Asunto: {paquete.asunto_correo}\n")
    print("\n".join("  " + l for l in cuerpo_correo.splitlines()))

    if faltantes:
        print(f"\n  Campos con {render.TEXTO_FALTA}: {', '.join(faltantes)}")
    for a in avisos:
        print(f"  aviso: {a}")

    print(f"\n  CV generado -> {ruta_docx.relative_to(RAIZ)}")
    print(f"\nListo en {time.perf_counter() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
