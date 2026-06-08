import os
import io
import re

import fitz  # PyMuPDF
import google.generativeai as genai
from dotenv import load_dotenv
from fastapi import FastAPI, Form, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

app = FastAPI(title="War Machine - Revisor de CVs")

# ── Secciones editables del prompt (valores por defecto) ──────────────────────

DEFAULT_ROL = (
    "Actúa como un especialista en Selección Internacional y Auditoría de CVs. "
    "Tu objetivo es revisar el Currículum Vitae que te proporcionaré y redactar "
    "un correo de feedback personalizado y directo, estructurado bajo los estándares "
    "globales del Modelo Harvard y filtros ATS."
)

DEFAULT_REGLAS = """Aplica estrictamente las siguientes reglas internacionales de empleabilidad:
1. Datos de contacto: nombre completo, ciudad y país, LinkedIn, correo y celular con código de país. Exigir eliminación de direcciones exactas, referencias personales o datos redundantes (fecha de nacimiento, estado civil, DNI). Fotografía opcional solo si es formal con fondo neutro.
2. Resumen profesional: Directo, en tercera persona impersonal, máximo 5 líneas, enfocado en sectores y competencias técnicas.
3. Formato Estructural: Una sola columna limpia con fondo blanco. Dos columnas, barras laterales, gráficos de barras o fondos de color son incompatibles con ATS.
4. Sección Educación: Priorizar estudios superiores. Eliminar educación escolar por completo.
5. Experiencia y Voluntariados: Redacción impersonal. Cada bullet inicia con Verbo de Acción en infinitivo (Optimizar, Diseñar, Desarrollar, Implementar, Coordinar).
6. Enfoque en Logros: Cada función debe incluir una métrica cuantitativa o indicador de escala.
7. Habilidades: Dividir en idiomas con nivel técnico y herramientas/hard skills. Eliminar secciones de habilidades blandas aisladas."""

DEFAULT_TONO = """CRITERIO DE EVALUACIÓN:
- Perfil sólido → párrafo 1 motivador, validando fortalezas reales.
- Vacíos críticos → párrafo 1 honesto, empático y realista."""

DEFAULT_ESTRUCTURA = """Genera EXCLUSIVAMENTE el correo en este formato, sin texto adicional antes ni después:

Asunto: Feedback de tu CV - Programa de Prácticas Internacionales / {ep_name}

Hola, {ep_first_name}.
Espero que estés muy bien.

[Párrafo 1: Evaluación del Perfil]

[Párrafo 2: El Reto Estructural - Filtros ATS y Formato Harvard]

[Párrafo 3: Introducción al Cuestionario]

[Lista de Preguntas Directas en viñetas por cada experiencia, voluntariado o proyecto]

[Párrafo de Cierre y Llamado a la Acción]

Saludos cordiales,
{reviewer_name} - Talent Development"""

DEFAULT_LIMITES = """OTROS LÍMITES:
• El correo no debe exceder 400 palabras en total.
• La lista de preguntas no debe superar 8 viñetas.
• Cada párrafo de texto debe tener máximo 5 líneas.
• Responder siempre en español, sin importar el idioma del CV.
• No repetir información que ya figura explícitamente en el CV.
• No inventar ni asumir datos que no estén en el CV."""

FIXED_FORMAT_INSTRUCTION = (
    'IMPORTANTE: El correo se enviará como TEXTO PLANO. NO uses formato Markdown: '
    'no uses asteriscos para negritas (**), ni almohadillas (#), ni guiones bajos. '
    'Para las viñetas usa el carácter "•" al inicio de cada línea. '
    'No uses ningún símbolo de formato.'
)


def build_prompt(
    sections: dict,
    opp_name: str,
    opp_desc: str,
    ep_name: str,
    ep_first_name: str,
    reviewer_name: str,
    cv_text: str,
) -> str:
    rol = sections.get("rol") or DEFAULT_ROL
    reglas = sections.get("reglas") or DEFAULT_REGLAS
    tono = sections.get("tono") or DEFAULT_TONO
    estructura = sections.get("estructura") or DEFAULT_ESTRUCTURA
    limites = sections.get("limites") or DEFAULT_LIMITES

    try:
        estructura = estructura.format(
            ep_name=ep_name,
            ep_first_name=ep_first_name,
            reviewer_name=reviewer_name,
        )
    except (KeyError, ValueError):
        pass

    return (
        f"{rol}\n\n"
        f"{reglas}\n\n"
        f"{tono}\n\n"
        f"La oportunidad a la que postula el candidato es: {opp_name}\n"
        f"Descripción de la oportunidad: {opp_desc}\n\n"
        f"{limites}\n\n"
        f"{FIXED_FORMAT_INSTRUCTION}\n\n"
        f"{estructura}\n\n"
        f"--- INICIO DEL CURRÍCULUM VITAE ---\n"
        f"{cv_text}\n"
        f"--- FIN DEL CURRÍCULUM VITAE ---"
    )


def extract_pdf_text(file_bytes: bytes) -> str:
    text_parts = []
    with fitz.open(stream=file_bytes, filetype="pdf") as doc:
        for page in doc:
            text_parts.append(page.get_text())
    return "\n".join(text_parts).strip()


def extract_docx_text(file_bytes: bytes) -> str:
    from docx import Document
    doc = Document(io.BytesIO(file_bytes))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if cell.text.strip():
                    parts.append(cell.text.strip())
    return "\n".join(parts).strip()


def clean_markdown(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"__(.+?)__", r"\1", text)
    text = re.sub(r"(?m)^(\s*)[\*\-\+]\s+", r"\1• ", text)
    text = re.sub(r"\*(.+?)\*", r"\1", text)
    text = re.sub(r"(?m)^#{1,6}\s+", "", text)
    return text


def parse_email(raw: str):
    subject = ""
    body = raw.strip()
    lines = body.splitlines()
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.lower().startswith("asunto:"):
            subject = stripped.split(":", 1)[1].strip()
            body = "\n".join(lines[i + 1:]).strip()
            break
    return subject, body


@app.post("/api/generate")
async def generate(
    ep_name: str = Form(...),
    ep_email: str = Form(...),
    reviewer_name: str = Form(...),
    opp_name: str = Form(...),
    opp_desc: str = Form(...),
    cv_text: str = Form(""),
    cv_file: UploadFile | None = File(None),
    prompt_rol: str = Form(""),
    prompt_reglas: str = Form(""),
    prompt_tono: str = Form(""),
    prompt_estructura: str = Form(""),
    prompt_limites: str = Form(""),
):
    if not GEMINI_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="Falta configurar GEMINI_API_KEY en el servidor.",
        )

    final_cv_text = cv_text.strip()
    if cv_file is not None and cv_file.filename:
        filename = cv_file.filename.lower()
        try:
            file_bytes = await cv_file.read()
            if filename.endswith(".pdf"):
                final_cv_text = extract_pdf_text(file_bytes)
            elif filename.endswith(".docx"):
                final_cv_text = extract_docx_text(file_bytes)
            else:
                raise HTTPException(
                    status_code=400,
                    detail="Solo se aceptan archivos PDF o DOCX.",
                )
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(
                status_code=400,
                detail="No se pudo leer el archivo. Verificá que sea un PDF o DOCX válido.",
            )

    if not final_cv_text:
        raise HTTPException(
            status_code=400,
            detail="Debés subir un PDF/DOCX del CV o pegar el texto del CV.",
        )

    ep_first_name = ep_name.strip().split(" ")[0] if ep_name.strip() else ep_name

    prompt = build_prompt(
        sections={
            "rol": prompt_rol,
            "reglas": prompt_reglas,
            "tono": prompt_tono,
            "estructura": prompt_estructura,
            "limites": prompt_limites,
        },
        opp_name=opp_name,
        opp_desc=opp_desc,
        ep_name=ep_name,
        ep_first_name=ep_first_name,
        reviewer_name=reviewer_name,
        cv_text=final_cv_text,
    )

    try:
        model = genai.GenerativeModel("gemini-2.5-flash")
        response = model.generate_content(prompt)
        raw_output = (response.text or "").strip()
    except Exception as e:
        raise HTTPException(
            status_code=502,
            detail=f"Error al comunicarse con Gemini: {e}",
        )

    if not raw_output:
        raise HTTPException(
            status_code=502,
            detail="Gemini no devolvió ningún contenido. Intentá de nuevo.",
        )

    subject, body = parse_email(raw_output)
    body = clean_markdown(body)
    if not subject:
        subject = f"Feedback de tu CV - Programa de Prácticas Internacionales / {ep_name}"

    return JSONResponse({"subject": subject, "body": body})


@app.get("/api/health")
async def health():
    return {"status": "ok", "gemini_configured": bool(GEMINI_API_KEY)}


_STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
if os.path.isdir(_STATIC_DIR):
    @app.get("/")
    async def root():
        return FileResponse(os.path.join(_STATIC_DIR, "index.html"))

    app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")
