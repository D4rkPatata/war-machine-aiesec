"""
Genera `data/template_cv_tags.docx`: la plantilla de salida con tags Jinja2
para docxtpl.

NO modifica `data/template_cv.docx` (el original de AIESEC), que se conserva
solo como referencia visual.

Qué corrige respecto del original:
  1. Las fechas se alinean con un TAB STOP DERECHO real (6.26") en vez de
     rellenos de espacios literales, que se descuadran con cualquier nombre
     de empresa de largo distinto.
  2. La separación entre bloques sale de space_before/space_after, no de
     párrafos vacíos: si una sección queda vacía no deja huecos huérfanos.
  3. Estilos de Word con nombre (WM *) en vez de formato directo run por run.
  4. Secciones condicionales: sin voluntariados, el header desaparece.
  5. Se elimina el texto "(incluir pre y post grado)", que era una
     instrucción para el humano que llenaba la plantilla.
  6. Los headers van en INGLÉS (EDUCATION, WORK EXPERIENCE, ...): el CV de
     salida es siempre en inglés porque las oportunidades de Global Talent
     las lee un reclutador internacional. El CV de entrada puede venir en
     español y se traduce en la Fase 2c.

Se mantiene: Arial 10.5pt, headers de sección en negrita y mayúsculas,
header centrado, cuerpo justificado, viñetas nativas de Word, una sola
columna sin tablas ni cajas de texto (ATS-safe).

Uso:  python scripts/build_template.py
"""

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Inches, Pt

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "data" / "template_cv_tags.docx"

# A4. Márgenes de 0.85": un CV bien armado tiene que entrar en una página, y
# 1" por lado desperdicia casi 4 líneas de contenido. Sigue siendo un margen
# holgado y perfectamente imprimible.
ANCHO_PAGINA = Emu(7556500)
ALTO_PAGINA = Emu(10693400)
MARGEN = Inches(0.85)
# El tab derecho se deriva del margen: si cambia uno, el otro lo sigue.
TAB_DERECHO = Emu(int(ANCHO_PAGINA) - 2 * int(MARGEN))

FUENTE = "Arial"
TAM_BASE = Pt(10.5)
GRIS_LINEA = "BFBFBF"

# numId que el estilo "List Bullet" de la plantilla base de python-docx trae
# definido en word/numbering.xml.
NUM_ID_VINETA = "1"


# ── helpers de estilo ────────────────────────────────────────────────────────


def _fuente(estilo, tam=TAM_BASE, negrita=False, cursiva=False, color=None):
    f = estilo.font
    f.name = FUENTE
    f.size = tam
    f.bold = negrita
    f.italic = cursiva
    if color:
        f.color.rgb = color
    # python-docx solo escribe w:ascii; Word necesita además eastAsia y cs
    # para no caer en Calibri con caracteres acentuados.
    rpr = estilo.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), FUENTE)
    return estilo


def _parrafo(
    estilo, antes=0, despues=0, alineacion=None, interlineado=1.0,
    pegar_al_siguiente=False,
):
    pf = estilo.paragraph_format
    pf.space_before = Pt(antes)
    pf.space_after = Pt(despues)
    pf.line_spacing = interlineado
    pf.widow_control = True
    # Evita que un header de sección o un nombre de empresa queden solos al
    # pie de una página, con su contenido en la siguiente.
    pf.keep_with_next = pegar_al_siguiente
    if alineacion is not None:
        pf.alignment = alineacion
    return estilo


def _borde_inferior(estilo):
    """Línea fina bajo el header de sección. Es un borde de párrafo, no una
    tabla ni un shape: no rompe el parseo ATS."""
    ppr = estilo.element.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")  # 0.75pt
    bottom.set(qn("w:space"), "2")
    bottom.set(qn("w:color"), GRIS_LINEA)
    pbdr.append(bottom)
    ppr.append(pbdr)
    return estilo


def _tab_derecho(estilo):
    estilo.paragraph_format.tab_stops.add_tab_stop(
        TAB_DERECHO, WD_TAB_ALIGNMENT.RIGHT
    )
    return estilo


def crear_estilos(doc):
    from docx.enum.style import WD_STYLE_TYPE

    estilos = doc.styles

    # Base del documento: si algo se cuela sin estilo, igual sale en Arial.
    _fuente(estilos["Normal"])
    _parrafo(estilos["Normal"], despues=0)

    def nuevo(nombre):
        return estilos.add_style(nombre, WD_STYLE_TYPE.PARAGRAPH)

    _parrafo(
        _fuente(nuevo("WM Nombre"), tam=Pt(13), negrita=True),
        despues=2,
        alineacion=WD_ALIGN_PARAGRAPH.CENTER,
    )
    _parrafo(
        _fuente(nuevo("WM Contacto")),
        despues=12,
        alineacion=WD_ALIGN_PARAGRAPH.CENTER,
    )
    _parrafo(
        _fuente(nuevo("WM Resumen")),
        despues=8,
        alineacion=WD_ALIGN_PARAGRAPH.JUSTIFY,
        interlineado=1.08,
    )
    _borde_inferior(
        _parrafo(
            _fuente(nuevo("WM Seccion"), negrita=True),
            antes=8, despues=5, pegar_al_siguiente=True,
        )
    )
    _tab_derecho(
        _parrafo(
            _fuente(nuevo("WM Entidad"), negrita=True),
            antes=5, pegar_al_siguiente=True,
        )
    )
    _tab_derecho(
        _parrafo(
            _fuente(nuevo("WM Cargo"), negrita=True),
            despues=2, pegar_al_siguiente=True,
        )
    )
    _parrafo(_fuente(nuevo("WM Sub"), cursiva=True), despues=2)
    _parrafo(
        _fuente(nuevo("WM Cuerpo")),
        despues=3,
        alineacion=WD_ALIGN_PARAGRAPH.JUSTIFY,
        interlineado=1.08,
    )
    _parrafo(
        _fuente(nuevo("WM Logros"), negrita=True),
        antes=3, despues=2, pegar_al_siguiente=True,
    )

    # Las viñetas heredan de List Bullet, que ya trae una numPr válida en la
    # plantilla por defecto de python-docx. docxtpl la clona intacta en el for.
    est_bullet = estilos.add_style("WM Bullet", WD_STYLE_TYPE.PARAGRAPH)
    est_bullet.base_style = estilos["List Bullet"]
    _fuente(est_bullet)
    _parrafo(est_bullet, despues=2, alineacion=WD_ALIGN_PARAGRAPH.JUSTIFY,
             interlineado=1.08)
    est_bullet.paragraph_format.left_indent = Inches(0.25)
    est_bullet.paragraph_format.first_line_indent = Inches(-0.18)


# ── construcción del documento ───────────────────────────────────────────────


def p(doc, estilo, texto=""):
    parrafo = doc.add_paragraph(style=estilo)
    if texto:
        parrafo.add_run(texto)
    return parrafo


def bullet(doc, texto):
    """Viñeta con numPr estampada en el propio párrafo, no solo heredada del
    estilo: Google Docs (de donde salió la plantilla original) a veces ignora
    la numeración que viene por herencia de estilo."""
    parrafo = p(doc, "WM Bullet", texto)
    ppr = parrafo._p.get_or_add_pPr()
    numpr = OxmlElement("w:numPr")
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    numid = OxmlElement("w:numId")
    numid.set(qn("w:val"), NUM_ID_VINETA)
    numpr.append(ilvl)
    numpr.append(numid)
    ppr.append(numpr)
    return parrafo


def ctrl(doc, tag):
    """Párrafo que contiene SOLO un tag de control Jinja2. docxtpl elimina el
    párrafo entero al renderizar, así que no deja línea en blanco."""
    return p(doc, "WM Cuerpo", tag)


def construir():
    doc = Document()

    sec = doc.sections[0]
    sec.page_width, sec.page_height = ANCHO_PAGINA, ALTO_PAGINA
    sec.left_margin = sec.right_margin = MARGEN
    sec.top_margin = sec.bottom_margin = MARGEN

    crear_estilos(doc)

    # Header ─────────────────────────────────────────────────────────────────
    p(doc, "WM Nombre", "{{r nombre }}")
    p(doc, "WM Contacto", "{{r contacto }}")

    # Resumen de perfil ──────────────────────────────────────────────────────
    p(doc, "WM Resumen", "{{ resumen_perfil }}")

    # Educación ──────────────────────────────────────────────────────────────
    p(doc, "WM Seccion", "EDUCATION")
    ctrl(doc, "{%p for e in educacion %}")
    p(doc, "WM Entidad", "{{ e.institucion }}\t{{r e.fechas }}")
    p(doc, "WM Sub", "{{ e.titulo }}")
    ctrl(doc, "{%p endfor %}")

    # Experiencia laboral ────────────────────────────────────────────────────
    ctrl(doc, "{%p if experiencia_laboral %}")
    p(doc, "WM Seccion", "WORK EXPERIENCE")
    ctrl(doc, "{%p for x in experiencia_laboral %}")
    # Las fechas van en la línea de la empresa, no en la del cargo: es el
    # formato estándar, y evita que queden huérfanas cuando el CV no declara
    # un cargo distinto del nombre de la entidad.
    p(doc, "WM Entidad", "{{ x.empresa }}\t{{r x.fechas }}")
    ctrl(doc, "{%p if x.cargo %}")
    p(doc, "WM Cargo", "{{ x.cargo }}")
    ctrl(doc, "{%p endif %}")
    p(doc, "WM Cuerpo", "{{ x.descripcion }}")
    ctrl(doc, "{%p if x.logros %}")
    p(doc, "WM Logros", "Key achievements:")
    ctrl(doc, "{%p endif %}")
    ctrl(doc, "{%p for l in x.logros %}")
    bullet(doc, "{{ l }}")
    ctrl(doc, "{%p endfor %}")
    ctrl(doc, "{%p endfor %}")
    ctrl(doc, "{%p endif %}")

    # Voluntariados ──────────────────────────────────────────────────────────
    ctrl(doc, "{%p if voluntariados %}")
    p(doc, "WM Seccion", "VOLUNTEERING")
    ctrl(doc, "{%p for v in voluntariados %}")
    p(doc, "WM Entidad", "{{ v.organizacion }}\t{{r v.fecha }}")
    p(doc, "WM Sub", "{{ v.rol }}")
    p(doc, "WM Cuerpo", "{{ v.descripcion }}")
    ctrl(doc, "{%p endfor %}")
    ctrl(doc, "{%p endif %}")

    # Conocimientos ──────────────────────────────────────────────────────────
    ctrl(doc, "{%p if conocimientos %}")
    p(doc, "WM Seccion", "SKILLS")
    ctrl(doc, "{%p for c in conocimientos %}")
    bullet(doc, "{{ c }}")
    ctrl(doc, "{%p endfor %}")
    ctrl(doc, "{%p endif %}")

    # Idiomas ────────────────────────────────────────────────────────────────
    ctrl(doc, "{%p if idiomas %}")
    p(doc, "WM Seccion", "LANGUAGES")
    ctrl(doc, "{%p for i in idiomas %}")
    bullet(doc, "{{ i }}")
    ctrl(doc, "{%p endfor %}")
    ctrl(doc, "{%p endif %}")

    return doc


if __name__ == "__main__":
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    construir().save(DESTINO)
    print(f"OK -> {DESTINO}")
