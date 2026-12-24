"""
Resumidor Obsidian: local web page that turns PDFs into Obsidian study notes.

    python app.py
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import gradio as gr
from gradio.themes.utils import sizes

from ask_tab import AskTab
from file_storage import OUTPUT_DIR, parse_folder
from local_ai import (
    AiUnavailableError,
    LocalAi,
    choose_default_model,
    list_chat_models,
)
from pipeline import DocumentProgress, ExistingNotePolicy, Stage, generate_notes
from temporary_files import TemporarySession
from views import (
    render_ai_status,
    render_announcement,
    render_message,
    render_note_preview,
    render_progress,
)

STYLESHEET = Path(__file__).with_name("styles.css")
AI_CHECK_SECONDS = 5
TEMPORARY_PDF_SECONDS = 24 * 3600  # uploaded copies must outlive the longest batch
SYSTEM_FONTS = ["system-ui", "Segoe UI", "sans-serif"]  # nothing is downloaded

THEME = gr.themes.Base(
    font=SYSTEM_FONTS,
    font_mono=["Consolas", "monospace"],
    text_size=sizes.text_lg,
)


# ------------------------------------------------------------------- actions
def create_notes(
    pdf_files: list[str] | None,
    cards_per_section: int,
    folder: str,
    model: str | None,
    existing_note_policy: str,
    use_wikilinks: bool,
) -> Iterator[dict]:
    problem = _find_problem(pdf_files, model)
    if problem:
        yield {message: gr.update(value=render_message(problem), visible=True)}
        return

    finished_count = 0
    output_dir = parse_folder(folder)
    for documents in generate_notes(
        [Path(pdf_file) for pdf_file in pdf_files],
        output_dir,
        LocalAi(model, int(cards_per_section)),
        ExistingNotePolicy(existing_note_policy),
        use_wikilinks,
    ):
        is_working = any(
            document.stage not in (Stage.DONE, Stage.FAILED) for document in documents
        )
        view = {
            progress: render_progress(documents),
            announcement: render_announcement(documents),
            documents_state: documents,
            message: gr.update(visible=False),
            **_toggle_working(is_working),
        }
        finished_notes = _list_finished_notes(documents)
        if not finished_notes:
            view |= {preview: "", note_selector: gr.update(visible=False)}
        elif len(finished_notes) > finished_count:
            # Only now, so cards opened by the user stay open while others are written.
            finished_count = len(finished_notes)
            view |= _show_latest_note(documents, finished_notes)
        view[open_folder_button] = gr.update(visible=bool(finished_notes))
        yield view


def _find_problem(pdf_files: list[str] | None, model: str | None) -> str | None:
    if not pdf_files:
        return "Carga al menos un PDF para empezar."
    try:
        list_chat_models()
    except AiUnavailableError as error:
        return str(error)
    if not model:
        return "Elige un modelo en «Más opciones»."
    return None


def _toggle_working(is_working: bool) -> dict:
    label = "Creando apuntes…" if is_working else "Crear apuntes"
    return {
        create_button: gr.update(value=label, interactive=not is_working),
        stop_button: gr.update(visible=is_working),
    }


def _list_finished_notes(documents: list[DocumentProgress]) -> list[tuple[str, int]]:
    return [
        (document.note_path.stem, position)
        for position, document in enumerate(documents)
        if document.stage is Stage.DONE
    ]


def _show_latest_note(
    documents: list[DocumentProgress], finished_notes: list[tuple[str, int]]
) -> dict:
    latest_position = finished_notes[-1][1]
    return {
        preview: render_note_preview(documents[latest_position]),
        note_selector: gr.update(
            choices=finished_notes,
            value=latest_position,
            visible=len(finished_notes) > 1,
        ),
    }


def stop_creating(documents: list[DocumentProgress]) -> dict:
    for document in documents:
        if document.stage not in (Stage.DONE, Stage.FAILED):
            document.stage = Stage.FAILED
            document.error = "Detenido antes de terminar. No se guardó."
    return {progress: render_progress(documents), **_toggle_working(False)}


def show_note(documents: list[DocumentProgress], position: int) -> str:
    return render_note_preview(documents[position])


def open_folder(folder: str) -> None:
    output_dir = parse_folder(folder)
    if output_dir.is_dir() and hasattr(os, "startfile"):
        os.startfile(output_dir)
    else:
        gr.Info(f"Tus apuntes están en {output_dir.resolve()}")


def refresh_ai(selected_model: str | None, previous_status: str | None) -> dict:
    """Check the AI periodically, touching the page only when something changes."""
    models, error = [], None
    try:
        models = list_chat_models()
    except AiUnavailableError as unavailable:
        error = str(unavailable)

    status = render_ai_status(models, error)
    view = {}
    if status != previous_status:
        view |= {ai_status: status, ai_status_state: status}
    if models and (selected_model not in models or status != previous_status):
        model = selected_model if selected_model in models else choose_default_model(models)
        view[model_selector] = gr.update(choices=models, value=model)
    return view or {ai_status_state: status}


# -------------------------------------------------------------------- layout
temporary_session = TemporarySession()
# Gradio reads it when the page is built and again on every upload.
os.environ["GRADIO_TEMP_DIR"] = str(temporary_session.folder)

with gr.Blocks(
    title="Resumidor Obsidian",
    analytics_enabled=False,
    delete_cache=(TEMPORARY_PDF_SECONDS, TEMPORARY_PDF_SECONDS),
) as ui:
    documents_state = gr.State([])
    ai_status_state = gr.State(None)

    with gr.Row(elem_id="page-header"):
        gr.HTML(
            "<h1>Resumidor Obsidian</h1><p>Convierte tus PDFs en apuntes y tarjetas de "
            "repaso, sin que salgan de este computador.</p>",
            elem_id="page-title",
        )
        ai_status = gr.HTML(elem_id="ai-status")

    with gr.Tabs(elem_id="tabs"):
        with gr.Tab("Crear apuntes"):
            with gr.Row(elem_id="workspace"):
                with gr.Column(scale=5, min_width=320, elem_id="setup"):
                    pdf_files = gr.File(
                        label="Tus PDFs", file_count="multiple", file_types=[".pdf"], height=190
                    )
                    folder = gr.Textbox(
                        str(OUTPUT_DIR),
                        label="Carpeta donde se guardan",
                        info="Puedes pegar aquí la ruta de tu bóveda de Obsidian.",
                    )
                    cards_per_section = gr.Slider(
                        1, 6, value=3, step=1, label="Tarjetas de repaso por tema", buttons=[]
                    )
                    existing_note_policy = gr.Radio(
                        [
                            ("Conservarlo y crear otro", ExistingNotePolicy.KEEP.value),
                            ("Reemplazarlo", ExistingNotePolicy.REPLACE.value),
                        ],
                        value=ExistingNotePolicy.KEEP.value,
                        label="Si el apunte ya existe",
                    )
                    with gr.Accordion("Más opciones", open=False):
                        model_selector = gr.Dropdown(
                            [],
                            label="Modelo de IA",
                            info="Uno más grande resume mejor, pero tarda más.",
                        )
                        use_wikilinks = gr.Checkbox(
                            False,
                            label="Enlazar los conceptos entre apuntes",
                            info="Escribe cada concepto como [[enlace]] de Obsidian.",
                        )
                    message = gr.HTML(visible=False)
                    with gr.Row(elem_id="actions"):
                        create_button = gr.Button("Crear apuntes", variant="primary")
                        stop_button = gr.Button("Detener", visible=False)

                with gr.Column(scale=7, min_width=320, elem_id="results"):
                    progress = gr.HTML(render_progress([]), elem_id="progress")
                    announcement = gr.HTML(elem_id="announcement")
                    open_folder_button = gr.Button(
                        "Abrir carpeta", visible=False, elem_id="open-folder"
                    )
                    note_selector = gr.Dropdown([], label="Apunte que estás viendo", visible=False)
                    preview = gr.HTML(elem_id="preview")
        with gr.Tab("Preguntar"):
            with gr.Column(elem_id="ask-panel"):
                ask_tab = AskTab()

    creation = create_button.click(
        create_notes,
        [
            pdf_files,
            cards_per_section,
            folder,
            model_selector,
            existing_note_policy,
            use_wikilinks,
        ],
        [
            message,
            progress,
            announcement,
            documents_state,
            create_button,
            stop_button,
            open_folder_button,
            note_selector,
            preview,
        ],
        show_progress="hidden",
    )
    stop_button.click(
        stop_creating,
        documents_state,
        [progress, create_button, stop_button],
        cancels=creation,
        show_progress="hidden",
    )
    note_selector.input(
        show_note, [documents_state, note_selector], preview, show_progress="hidden"
    )
    open_folder_button.click(open_folder, folder)
    ask_tab.connect(folder, model_selector)
    gr.on(
        [ui.load, gr.Timer(AI_CHECK_SECONDS).tick],
        refresh_ai,
        [model_selector, ai_status_state],
        [ai_status, ai_status_state, model_selector],
        show_progress="hidden",
    )
    # The container must be a live region before its content changes.
    ui.load(
        None,
        js="() => document.querySelector('#announcement')"
        ".setAttribute('aria-live', 'polite')",
    )


if __name__ == "__main__":
    temporary_session.open()
    try:
        ui.launch(inbrowser=True, theme=THEME, css_paths=STYLESHEET, footer_links=[])
    finally:
        temporary_session.close()
