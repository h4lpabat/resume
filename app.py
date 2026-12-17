"""
Resumidor Obsidian: PDF -> markitdown -> Ollama (local) -> nota .md con sintaxis Obsidian.

Uso:
    pip install -r requirements.txt
    ollama pull qwen2.5:14b      # o qwen2.5:7b si quieres más velocidad
    python app.py
"""

from __future__ import annotations

import re
import time
from collections import Counter
from datetime import date
from pathlib import Path

import gradio as gr
import ollama
from markitdown import MarkItDown
from pydantic import BaseModel, Field

# ----------------------------- Configuración --------------------------------
OUTPUT_DIR = Path("salida_obsidian")
DEFAULT_MODEL = "qwen2.5:14b"  # ~9 GB en Q4: cabe en 12 GB con num_ctx 8192
NUM_CTX = 8192
CHUNK_CHARS = 6000  # tamaño aprox. de cada fragmento enviado al modelo


# ----------------------------- Esquemas (salida JSON) -----------------------
class Concepto(BaseModel):
    termino: str
    definicion: str


class Tarjeta(BaseModel):
    pregunta: str
    respuesta: str


class NotaSeccion(BaseModel):
    titulo: str = Field(description="Título corto de la sección")
    puntos_clave: list[str]
    conceptos: list[Concepto]
    tarjetas: list[Tarjeta]


class ResumenGlobal(BaseModel):
    resumen: str = Field(description="Resumen general de 3 a 5 frases")
    tags: list[str] = Field(description="3 a 6 etiquetas de una o dos palabras")


# ----------------------------- 1. PDF -> Markdown limpio --------------------
_md = MarkItDown()


def pdf_a_markdown(ruta: Path) -> str:
    return _md.convert(str(ruta)).text_content


def limpiar_markdown(texto: str) -> str:
    """Quita ruido típico de PDFs: encabezados/pies repetidos, números de página, imágenes."""
    texto = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", texto)  # imágenes
    texto = re.sub(r"(\w)-\n(\w)", r"\1\2", texto)  # palabras cortadas
    lineas = texto.splitlines()

    # Líneas cortas que se repiten muchas veces = encabezados/pies de página
    frecuencia = Counter(l.strip() for l in lineas if 3 < len(l.strip()) < 90)
    umbral = max(4, len(lineas) // 150)
    repetidas = {
        l for l, n in frecuencia.items() if n >= umbral and not l.startswith("#")
    }

    pagina = re.compile(r"^\s*(p[áa]gina\s*)?\d{1,4}(\s*(de|/)\s*\d{1,4})?\s*$", re.I)
    limpias = [
        l.rstrip() for l in lineas if l.strip() not in repetidas and not pagina.match(l)
    ]

    texto = "\n".join(limpias)
    texto = re.sub(r"[ \t]+\n", "\n", texto)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()


def dividir(texto: str, max_chars: int = CHUNK_CHARS) -> list[str]:
    """Agrupa párrafos hasta max_chars, preferiblemente cortando antes de un encabezado."""
    bloques, actual = [], ""
    for parrafo in texto.split("\n\n"):
        nuevo_tema = parrafo.lstrip().startswith("#")
        if actual and (
            len(actual) + len(parrafo) > max_chars
            or (nuevo_tema and len(actual) > max_chars * 0.5)
        ):
            bloques.append(actual.strip())
            actual = ""
        actual += parrafo + "\n\n"
    if actual.strip():
        bloques.append(actual.strip())
    return bloques


# ----------------------------- 2. Ollama ------------------------------------
def modelos_instalados() -> list[str]:
    try:
        resp = ollama.list()
        items = resp["models"] if isinstance(resp, dict) else resp.models
        nombres = [(m["model"] if isinstance(m, dict) else m.model) for m in items]
        return sorted(nombres) or [DEFAULT_MODEL]
    except Exception:
        return [DEFAULT_MODEL]


def _llamar(
    modelo: str, sistema: str, usuario: str, esquema: type[BaseModel]
) -> BaseModel:
    ultimo_error = None
    for _ in range(2):  # un reintento si el JSON sale mal
        try:
            r = ollama.chat(
                model=modelo,
                messages=[
                    {"role": "system", "content": sistema},
                    {"role": "user", "content": usuario},
                ],
                format=esquema.model_json_schema(),
                options={"temperature": 0.2, "num_ctx": NUM_CTX},
            )
            contenido = (
                r["message"]["content"] if isinstance(r, dict) else r.message.content
            )
            return esquema.model_validate_json(contenido)
        except Exception as e:  # noqa: BLE001
            ultimo_error = e
    raise RuntimeError(f"El modelo no devolvió un JSON válido: {ultimo_error}")


SISTEMA_SECCION = (
    "Eres un asistente que crea apuntes de estudio en español a partir de material de "
    "una especialización. Ignora relleno, publicidad, datos administrativos y repeticiones. "
    "Usa SOLO información presente en el texto; no inventes. "
    "Si el fragmento no tiene contenido académico útil, devuelve listas vacías."
)


def resumir_seccion(modelo: str, fragmento: str, n_tarjetas: int) -> NotaSeccion:
    usuario = (
        f"Genera para este fragmento:\n"
        f"- titulo: corto y descriptivo.\n"
        f"- puntos_clave: 3 a 7 ideas esenciales, frases breves.\n"
        f"- conceptos: términos importantes con definición de una frase.\n"
        f"- tarjetas: hasta {n_tarjetas} pares pregunta/respuesta para repasar "
        f"(preguntas claras y autocontenidas, respuestas breves).\n\n"
        f"FRAGMENTO:\n{fragmento}"
    )
    return _llamar(modelo, SISTEMA_SECCION, usuario, NotaSeccion)


def resumen_global(modelo: str, titulos_y_puntos: str) -> ResumenGlobal:
    sistema = "Eres un asistente académico. Responde en español y solo con lo que aparece en el texto."
    usuario = (
        "A partir de estos apuntes por sección, escribe un resumen general "
        "(3 a 5 frases) y 3 a 6 etiquetas.\n\n" + titulos_y_puntos[:8000]
    )
    return _llamar(modelo, sistema, usuario, ResumenGlobal)


# ----------------------------- 3. Sintaxis Obsidian -------------------------
def _tag(t: str) -> str:
    t = re.sub(r"[^\w\-/]", "", t.strip().lower().replace(" ", "-"))
    return t.lstrip("#-")


def _callout(tipo: str, titulo: str, cuerpo: str, plegable: bool = False) -> str:
    cabecera = f"> [!{tipo}]{'-' if plegable else ''} {titulo}".rstrip()
    lineas = [l for l in cuerpo.strip().splitlines()] or [""]
    return "\n".join([cabecera] + [f"> {l}" if l else ">" for l in lineas])


def render_obsidian(
    titulo: str,
    origen: str,
    glob: ResumenGlobal,
    secciones: list[NotaSeccion],
    wikilinks: bool,
) -> str:
    tags = ["resumen"] + [_tag(t) for t in glob.tags if _tag(t)]
    out = [
        "---",
        f'titulo: "{titulo}"',
        f'origen: "{origen}"',
        f"fecha: {date.today().isoformat()}",
        f"tags: [{', '.join(dict.fromkeys(tags))}]",
        "---",
        "",
        f"# {titulo}",
        "",
        _callout("abstract", "Resumen general", glob.resumen),
        "",
    ]

    tarjetas_total: list[Tarjeta] = []
    for s in secciones:
        out += [f"## {s.titulo}", ""]
        out += [f"- {p}" for p in s.puntos_clave]
        out.append("")
        for c in s.conceptos:
            nombre = f"[[{c.termino}]]" if wikilinks else f"**{c.termino}**"
            out += [
                _callout("info", c.termino, f"{nombre}: {c.definicion}", plegable=True),
                "",
            ]
        tarjetas_total += s.tarjetas

    # Tarjetas de repaso al final, sin duplicados
    vistas, unicas = set(), []
    for t in tarjetas_total:
        clave = t.pregunta.strip().lower()
        if clave not in vistas:
            vistas.add(clave)
            unicas.append(t)
    if unicas:
        out += ["## Tarjetas de repaso", ""]
        for t in unicas:
            out += [
                _callout("question", t.pregunta.strip(), t.respuesta, plegable=True),
                "",
            ]

    return "\n".join(out).rstrip() + "\n"


# ----------------------------- Pipeline -------------------------------------
def procesar_pdf(
    ruta: Path, modelo: str, n_tarjetas: int, wikilinks: bool, carpeta: Path, log
) -> Path:
    log(f"📄 Convirtiendo {ruta.name}…")
    limpio = limpiar_markdown(pdf_a_markdown(ruta))
    (carpeta / "_limpios").mkdir(parents=True, exist_ok=True)
    (carpeta / "_limpios" / f"{ruta.stem}.md").write_text(limpio, encoding="utf-8")

    fragmentos = dividir(limpio)
    log(f"   {len(limpio):,} caracteres → {len(fragmentos)} fragmentos")

    secciones: list[NotaSeccion] = []
    for i, frag in enumerate(fragmentos, 1):
        log(f"   🧠 Resumiendo fragmento {i}/{len(fragmentos)}…")
        try:
            nota = resumir_seccion(modelo, frag, n_tarjetas)
        except RuntimeError as e:
            log(f"   ⚠️ Fragmento {i} omitido: {e}")
            continue
        if nota.puntos_clave or nota.conceptos or nota.tarjetas:
            secciones.append(nota)

    if not secciones:
        raise RuntimeError("No se obtuvo contenido útil de este PDF.")

    resumen_in = "\n".join(
        f"{s.titulo}: " + "; ".join(s.puntos_clave[:4]) for s in secciones
    )
    glob = resumen_global(modelo, resumen_in)

    md = render_obsidian(
        ruta.stem.replace("_", " "), ruta.name, glob, secciones, wikilinks
    )
    destino = carpeta / f"{ruta.stem}.md"
    destino.write_text(md, encoding="utf-8")
    return destino


def ejecutar(archivos, modelo, n_tarjetas, wikilinks, carpeta_txt):
    if not archivos:
        yield "Sube al menos un PDF.", None, ""
        return
    carpeta = Path(carpeta_txt or OUTPUT_DIR)
    carpeta.mkdir(parents=True, exist_ok=True)

    registro: list[str] = []
    generados: list[str] = []
    preview = ""

    def log(msg: str):
        registro.append(msg)

    for f in archivos:
        ruta = Path(getattr(f, "name", f))
        inicio = time.time()
        try:
            destino = procesar_pdf(
                ruta, modelo, int(n_tarjetas), wikilinks, carpeta, log
            )
            generados.append(str(destino))
            preview = destino.read_text(encoding="utf-8")
            log(f"✅ {destino.name} listo ({time.time() - inicio:.0f}s)")
        except Exception as e:  # noqa: BLE001
            log(f"❌ {ruta.name}: {e}")
        yield "\n".join(registro), generados or None, preview

    log(f"\nCarpeta de salida: {carpeta.resolve()}")
    yield "\n".join(registro), generados or None, preview


# ----------------------------- Interfaz -------------------------------------
def construir_ui() -> gr.Blocks:
    with gr.Blocks(title="Resumidor Obsidian") as ui:
        gr.Markdown(
            "# 📚 Resumidor Obsidian\nPDF → apuntes + tarjetas de repaso, 100 % local."
        )
        with gr.Row():
            with gr.Column():
                archivos = gr.File(
                    label="PDFs", file_count="multiple", file_types=[".pdf"]
                )
                modelo = gr.Dropdown(
                    modelos_instalados(),
                    value=None,
                    label="Modelo de Ollama",
                    allow_custom_value=True,
                )
                n_tarjetas = gr.Slider(
                    1, 6, value=3, step=1, label="Tarjetas por sección"
                )
                wikilinks = gr.Checkbox(
                    False, label="Usar [[wikilinks]] en los conceptos"
                )
                carpeta = gr.Textbox(
                    str(OUTPUT_DIR), label="Carpeta de salida (tu bóveda de Obsidian)"
                )
                boton = gr.Button("Generar", variant="primary")
            with gr.Column():
                log = gr.Textbox(label="Progreso", lines=10, interactive=False)
                descargas = gr.File(label="Notas generadas", file_count="multiple")
        preview = gr.Markdown(label="Vista previa")

        ui.load(
            lambda: gr.update(
                choices=modelos_instalados(),
                value=(
                    DEFAULT_MODEL
                    if DEFAULT_MODEL in modelos_instalados()
                    else modelos_instalados()[0]
                ),
            ),
            outputs=modelo,
        )
        boton.click(
            ejecutar,
            [archivos, modelo, n_tarjetas, wikilinks, carpeta],
            [log, descargas, preview],
        )
    return ui


if __name__ == "__main__":
    construir_ui().queue().launch(inbrowser=True)
