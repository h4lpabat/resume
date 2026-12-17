"""
Resumidor Obsidian: PDF -> pypdfium2 -> Ollama (local) -> nota .md con sintaxis Obsidian.

Uso:
    pip install -r requirements.txt
    ollama pull qwen2.5:14b      # o qwen2.5:7b si quieres más velocidad
    python app.py
"""

from __future__ import annotations

import time
from pathlib import Path

import gradio as gr

from local_ai import DEFAULT_MODEL, modelos_instalados
from pipeline import procesar_pdf

OUTPUT_DIR = Path("salida_obsidian")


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
