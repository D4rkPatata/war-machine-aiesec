"""Escribe la plantilla a disco para poder abrirla en Word y mirarla.

La app NO usa este archivo: construye la plantilla en memoria desde
`app/plantilla.py`. Esto es solo para inspeccionarla.

Uso:  python scripts/build_template.py
"""

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from app.plantilla import construir  # noqa: E402

if __name__ == "__main__":
    destino = RAIZ / "data" / "template_cv_tags.docx"
    destino.parent.mkdir(parents=True, exist_ok=True)
    construir().save(destino)
    print(f"OK -> {destino}")
