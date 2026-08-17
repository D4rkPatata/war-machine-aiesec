# War Machine · CV Matcher IA

Adapta el CV de un EP a una oportunidad concreta usando **solo información que
ya existe en su CV original**, y devuelve preguntas de mejora para lo que le
falta.

Entrega tres cosas:

1. Un `.docx` con el CV reescrito y reordenado para esa oportunidad, en inglés.
2. Una lista de preguntas y sugerencias sobre lo que no cubre.
3. Un correo listo para enviarle, en español.

---

## Regla no negociable: cero alucinación

El sistema **nunca** agrega empresas, cargos, fechas, tecnologías,
certificaciones, métricas ni logros que no estén en el CV original. Si al
candidato le falta algo que la oportunidad pide, no se lo inventa: lo convierte
en una pregunta para que él decida si lo agrega.

Eso no se garantiza pidiéndoselo al modelo. Se garantiza con cuatro capas:

| Capa | Dónde | Qué hace |
|---|---|---|
| Superficie mínima | Fase 4 | El LLM solo puede tocar `resumen_perfil`, `descripcion` y `logros`. Contacto, educación, fechas y voluntariados los copia el código |
| Reconciliación por contenido | `services/generacion.py` | Empresa, cargo y fechas se reponen del CV fuente; cada logro se devuelve a la experiencia de la que salió |
| Capa 1 determinística | `services/validacion.py` | Números, siglas y nombres propios del texto generado tienen que existir literalmente en el CV fuente |
| Capa 2 LLM-as-judge | `services/validacion.py` | Compara cada par original ↔ reescrito y marca lo que no está respaldado |

Si alguna capa falla, se reintenta la Fase 4 con el feedback del validador. Si
se agotan los reintentos se devuelve el mejor intento, con la advertencia al
usuario y el detalle en los logs.

---

## Pipeline

```
Fase 1  parsing.py       PDF/DOCX -> texto (los PDF van íntegros a Gemini)
Fase 2a extraccion.py    CV -> JSON estructurado          } en paralelo
Fase 2b extraccion.py    oportunidad -> JSON (en inglés)  }
Fase 2c traduccion.py    CV -> inglés (solo si venía en español)
Fase 3  matching.py      requisitos vs CV -> directo / parcial / gap   [sin LLM]
        rubrica.py       9 categorías del marco -> señales blandas     [sin LLM]
Fase 4  generacion.py    CV reescrito y reordenado, con trazabilidad
Fase 5  validacion.py    anti-alucinación en dos capas (+ reintentos)
Fase 6  feedback.py      preguntas + correo
Fase 7  render.py        docxtpl -> .docx final
```

**Consumo por corrida:** 5–7 llamadas de generación + 1 de embeddings (cuota
aparte). A 10 corridas/día son ~60 de las 500 RPD disponibles.

---

## Decisiones que se tomaron contra el diseño original

Tres cosas del plan inicial no sobrevivieron al contacto con datos reales. Se
documentan acá porque el código sin este contexto parece arbitrario.

### 1. Los embeddings no deciden el matching

El diseño original clasificaba requisitos por similitud de embeddings. Se midió
contra un caso real (CV de marketing vs oportunidad de marketing):

| task_type | matches reales | falsos positivos | separación |
|---|---|---|---|
| `SEMANTIC_SIMILARITY` | desde 0.863 | hasta 0.842 | **+0.020** |
| `RETRIEVAL_QUERY/DOCUMENT` | desde 0.684 | hasta 0.686 | **−0.002** |

Ejemplos del fracaso: *"Conocimiento de Power BI"* contra *"Excel intermedio"*
da 0.842, y *"campañas B2B"* contra un resumen genérico da 0.822 — por encima
de varios matches legítimos.

La causa es estructural, no de umbral: todo el texto de un CV de marketing y
todos los requisitos de un puesto de marketing caen en la misma vecindad
semántica. El coseno responde *"¿esto habla de marketing?"*, que no es la
pregunta.

**Ahora decide la cobertura léxica con stemming y ponderación IDF.** Los
embeddings solo (a) rescatan paráfrasis que lo léxico no ve — "Mailchimp" cubre
"email marketing tools" — y solo hasta `match_parcial`, nunca a `match_directo`;
y (b) rankean qué evidencia mostrar. El rescate usa un umbral **relativo** a la
distribución de cada corrida, no absoluto.

Medido sobre los casos duros del mismo ejemplo: 7/8 correctos, contra 0/8 del
enfoque por embeddings.

### 2. La traza es por contenido, no por índice

La primera versión trazaba con rutas tipo `experiencia_laboral[0].logros[1]`.
Falló de la peor manera posible: el trabajo de la Fase 4 **es** reordenar las
experiencias, y al reordenarlas el modelo emitía el índice de la posición
nueva. El código entonces estampaba el nombre de una empresa sobre los logros
de otra — fabricando una atribución falsa que el CV original no tenía, peor que
la alucinación que intentaba prevenir.

Ahora la referencia es el contenido literal: el nombre exacto de la empresa y
el texto exacto del bullet original. Es estable frente a cualquier
reordenamiento y se verifica con comparación de strings.

### 3. Los PDF van completos a Gemini, no como texto extraído

PyMuPDF extrae bien un PDF de una columna. Los CVs reales casi nunca lo son.
Con una plantilla de dos columnas el texto sale con el orden de lectura
destrozado: el header `EDUCATION` aparece arriba pero su contenido queda al
final, y la barra lateral se intercala en el medio de una experiencia laboral.

Un PDF no tiene orden de lectura: tiene cajas con coordenadas. Gemini lee el
PDF con su disposición visual, así que se le manda el binario y el texto
extraído va solo como apoyo para la ortografía de nombres propios. El mismo
camino cubre el PDF escaneado, sin agregar dependencias de OCR.

---

## Idiomas

| Qué | Idioma | Por qué |
|---|---|---|
| CV de entrada | español o inglés | Lo que suba el EP |
| CV de salida | **siempre inglés** | Lo lee un reclutador internacional |
| Oportunidad extraída | **siempre inglés** | El matcher compara palabra por palabra: los dos lados tienen que estar en el mismo idioma |
| Preguntas y correo | **siempre español** | Es la conversación entre Talent Development y el EP |

La traducción del CV vive en su propio paso (Fase 2c) y no dentro de la
generación. Traducir es reescribir, y mezclado con la adaptación al puesto no
habría forma de distinguir *"lo tradujo"* de *"lo infló"*: `"Apoyo en reportes"
-> "Led reporting"` pasaría por traducción cuando es un ascenso inventado.
Separado, la tarea tiene un criterio binario y su salida se verifica en código
(misma cantidad de elementos, mismos números, mismos nombres propios).

---

## La rúbrica interna

`data/` incluye las 9 categorías del Marco de Evaluación 25.26. Se usan como
**checklist blando para decidir sobre qué preguntar**, nunca para clasificar ni
puntuar el CV.

Lo valioso de la rúbrica no son los pesos sino los vocabularios controlados
(`app/vocabularios.py`): la escala CEFR, y sobre todo las siglas de roles de
AIESEC (TL, VP, LCP, MCVP, MCP, RO, AI) — sin esa lista, Gemini no tiene forma
de saber qué es un "MCVP".

**Los pesos (10%, 30%, 15%…) y los puntajes (0.05, 0.12, 0.30…) no existen en
ningún archivo del proyecto.** Además, `services/feedback.py` filtra por regex
cualquier frase que se le escape al modelo con puntajes, porcentajes o
referencias al sistema de evaluación.

---

## Correr el proyecto

```bash
# dependencias
uv pip install -r requirements.txt

# .env
GEMINI_API_KEY=...

# la plantilla con tags (se versiona, pero se puede regenerar)
python scripts/build_template.py

# prueba end-to-end sin frontend, deja todos los intermedios en salida_prueba/
python scripts/run_pipeline.py --cv samples/diana.pdf --oportunidad samples/opp.txt
python scripts/run_pipeline.py --solo-analisis     # no gasta las fases 4-7

# servidor
uvicorn app.main:app --reload
```

### Endpoints

```
POST /api/analizar   multipart   Fases 1-3   ~15-30s
POST /api/generar    json        Fases 4-7   ~40-90s
GET  /api/health
```

Están partidos por el timeout de la función serverless y porque da un punto de
progreso real en la UI. El estado intermedio viaja por el navegador (no hay base
de datos); los scores numéricos se filtran antes de salir.

El `.docx` vuelve en base64 dentro del JSON: sin storage, sin archivos
temporales que limpiar, sin URLs que expiren.

---

## La plantilla

`data/template_cv.docx` es el original de AIESEC y **no se toca**: queda como
referencia. `scripts/build_template.py` genera `template_cv_tags.docx`, que es
la que usa el render.

Qué corrige respecto del original:

- Las fechas se alinean con un **tab stop derecho real**. El original las
  posicionaba con relleno de espacios literales, que se descuadra con cualquier
  nombre de empresa de largo distinto.
- La separación sale de `space_before/space_after`, no de párrafos vacíos: una
  sección vacía no deja huecos huérfanos.
- Secciones condicionales: sin voluntariados, el header desaparece.
- `keep_with_next` en headers y nombres de empresa, para que no queden solos al
  pie de una página.
- Estilos de Word con nombre (`WM *`) en vez de formato directo run por run.

Sigue siendo ATS-safe: una sola columna, sin tablas, sin cajas de texto, sin
gráficos.

### Campos faltantes

Lo que no está en el CV sale como **`[FALTA COMPLETAR]` en rojo y negrita**, y
vuelve en `campos_incompletos[]` para avisar en el frontend.

Los placeholders se inyectan en la Fase 7 y en ningún otro lado: **el LLM nunca
ve ese texto**. Si lo viera en el JSON de entrada podría tratarlo como un dato
o intentar rellenarlo.

Aplican a campos sueltos (contacto, fechas), nunca a secciones enteras: si no
hay voluntariados la sección desaparece y eso se vuelve una pregunta de la
Fase 6. Un CV que la persona va a mandar a un reclutador no puede tener un
encabezado vacío con un cartel abajo.

---

## Configuración

Todo lo ajustable está en `app/config.py` y se puede sobreescribir por `.env`:

| Variable | Default | Qué hace |
|---|---|---|
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Un solo modelo para todas las fases, para no repartir el consumo entre cuotas |
| `GEMINI_EMBED_MODEL` | `gemini-embedding-001` | Cuota independiente de la de generación |
| `UMBRAL_LEXICO_DIRECTO` | `0.55` | Cobertura léxica para dar un requisito por cubierto |
| `UMBRAL_LEXICO_PARCIAL` | `0.25` | Por debajo de esto es `gap` |
| `UMBRAL_RESCATE_Z` | `1.8` | Cuánto tiene que despegarse el coseno de la mediana para rescatar un gap a parcial |
| `MAX_REINTENTOS_GENERACION` | `1` | Reintentos de la Fase 4 cuando el validador rechaza |

---

## Logs

Cada corrida tiene un id corto que aparece en todas sus líneas, para poder
seguir una ejecución completa aunque haya varias en paralelo:

```
16:33:46 INFO  [3cd94e] [FASE-2a] CV extraído | experiencias=4 educacion=2 idiomas=1
16:33:48 INFO  [3cd94e] [FASE-3] matching listo | directos=9 parciales=10 gaps=8
16:34:01 INFO  [3cd94e] [FASE-5.1] capa determinística OK
16:34:06 ERROR [3cd94e] [FASE-5.2] afirmaciones no soportadas | total=1
```
