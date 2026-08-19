"""Endpoints del pipeline."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from ..config import get_settings
from ..logging_conf import logger_corrida
from ..plantilla import plantilla_bytes
from ..schemas.api import (
    PeticionGeneracion,
    RespuestaAnalisis,
    RespuestaGeneracion,
    ResumenValidacion,
)
from ..services import parsing, pipeline, render
from ..services.gemini import ErrorGemini
from ..services.parsing import ErrorParsing

router = APIRouter(prefix="/api", tags=["pipeline"])


def _exigir_config() -> None:
    if not get_settings().configurado:
        raise HTTPException(
            status_code=500, detail="Falta configurar GEMINI_API_KEY en el servidor."
        )


def _sin_scores(respuesta: RespuestaAnalisis) -> RespuestaAnalisis:
    """Saca los scores numéricos antes de que el payload salga al navegador.

    Los estados (match_directo / parcial / gap) sí viajan porque la Fase 4 los
    necesita de vuelta. Los números no los necesita nadie del lado del cliente
    y son lo único que podría leerse como un puntaje.
    """
    for r in respuesta.matching.requisitos:
        for ev in r.evidencias:
            ev.score = 0.0
    return respuesta


@router.post("/analizar", response_model=RespuestaAnalisis)
async def analizar(
    opp_desc: str = Form(...),
    opp_name: str = Form(""),
    cv_text: str = Form(""),
    cv_file: UploadFile | None = File(None),
):
    """Fases 1-3: parsea el CV, extrae ambos JSON y calcula el matching."""
    _exigir_config()
    log = logger_corrida()
    log.fase(0, "inicio /analizar", oportunidad=(opp_name or "-")[:40])

    if not opp_desc.strip():
        raise HTTPException(
            status_code=400, detail="Pegá la descripción de la oportunidad."
        )

    try:
        if cv_file is not None and cv_file.filename:
            crudo = parsing.parsear(
                await cv_file.read(), cv_file.filename, log=log
            )
        elif cv_text.strip():
            crudo = parsing.desde_texto(cv_text, log=log)
        else:
            raise HTTPException(
                status_code=400,
                detail="Subí el CV en PDF o DOCX, o pegá el texto del CV.",
            )
    except ErrorParsing as e:
        log.fase_error(1, str(e))
        raise HTTPException(status_code=400, detail=str(e)) from e

    try:
        cv, jd, matching, avisos = await pipeline.analizar(
            crudo, opp_desc, opp_name, log=log
        )
    except ErrorGemini as e:
        log.fase_error(2, f"{e.mensaje} (codigo={e.codigo})")
        raise HTTPException(status_code=e.codigo, detail=e.mensaje) from e

    log.fase(0, "fin /analizar OK")
    return _sin_scores(
        RespuestaAnalisis(
            corrida_id=log.corrida_id,
            cv_json=cv,
            jd_json=jd,
            matching=matching,
            avisos=avisos,
        )
    )


@router.post("/generar", response_model=RespuestaGeneracion)
async def generar(peticion: PeticionGeneracion):
    """Fases 4-7: redacta, valida, arma el feedback y devuelve el .docx."""
    _exigir_config()
    log = logger_corrida(peticion.corrida_id or None)
    log.fase(0, "inicio /generar")

    try:
        (
            datos, nombre_archivo, faltantes, paquete, cuerpo_correo, validacion,
        ) = await pipeline.generar(
            peticion.cv_json,
            peticion.jd_json,
            peticion.matching,
            log=log,
            ep_nombre=peticion.datos_ep.ep_name,
            reviewer=peticion.datos_ep.reviewer_name,
            nombre_oportunidad=peticion.datos_ep.opp_name,
        )
    except ErrorGemini as e:
        log.fase_error(4, f"{e.mensaje} (codigo={e.codigo})")
        raise HTTPException(status_code=e.codigo, detail=e.mensaje) from e
    except render.ErrorRender as e:
        log.fase_error(7, str(e))
        raise HTTPException(status_code=500, detail=str(e)) from e

    avisos: list[str] = []
    if faltantes:
        avisos.append(
            "El CV se generó con "
            f"{len(faltantes)} campo(s) marcados en rojo como "
            f"«{render.TEXTO_FALTA}»: {', '.join(faltantes[:6])}. "
            "Completalos antes de enviarlo."
        )
    if not validacion.aprobado:
        # Al usuario no se le detalla qué falló: se le pide que revise. El
        # detalle queda en los logs, que es donde sirve.
        avisos.append(
            "Revisá el CV generado con atención antes de usarlo: algunas frases "
            "podrían no reflejar exactamente lo que dice tu CV original."
        )

    log.fase(0, "fin /generar OK", aprobado=validacion.aprobado)
    return RespuestaGeneracion(
        corrida_id=log.corrida_id,
        docx_base64=render.a_base64(datos),
        filename=nombre_archivo,
        sugerencias=paquete.sugerencias,
        asunto_correo=paquete.asunto_correo,
        cuerpo_correo=cuerpo_correo,
        campos_incompletos=faltantes,
        validacion=ResumenValidacion(
            aprobado=validacion.aprobado,
            intentos=validacion.intentos,
            problemas_restantes=len(validacion.resumen_problemas()),
        ),
        avisos=avisos,
    )


@router.get("/health")
async def health():
    cfg = get_settings()
    return {
        "status": "ok",
        "gemini_configurado": cfg.configurado,
        "modelo": cfg.gemini_model,
        "modelo_embeddings": cfg.gemini_embed_model,
        "plantilla": len(plantilla_bytes()) > 0,
    }
