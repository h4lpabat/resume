"""HTML fragments of the interface. Every dynamic text is escaped."""

from __future__ import annotations

from html import escape

from notes import merge_repeated_cards, merge_repeated_concepts
from pipeline import DocumentProgress, Stage

ICON_PATHS = {
    "done": '<path d="M4.5 10.5l3.5 3.5 7.5-8"/>',
    "warning": '<path d="M10 3.5l7.5 13h-15z"/><path d="M10 8.5v3.5M10 14.3v.2"/>',
    "failed": '<path d="M5.5 5.5l9 9M14.5 5.5l-9 9"/>',
    "waiting": '<circle cx="10" cy="10" r="6.5"/><path d="M10 6.5V10l2.5 1.5"/>',
    "working": '<path d="M16.5 10A6.5 6.5 0 1 1 10 3.5"/>',
}


def icon(name: str) -> str:
    return (
        f'<svg class="icon icon-{name}" viewBox="0 0 20 20" aria-hidden="true">'
        f"{ICON_PATHS[name]}</svg>"
    )


# ----------------------------------------------------------------- AI status
def render_ai_status(models: list[str], error: str | None) -> str:
    if error:
        icon_name, message = "failed", escape(error)
    elif not models:
        icon_name = "warning"
        message = (
            "Ollama está abierto, pero no tiene modelos. Instala uno desde PowerShell "
            "con <code>ollama pull qwen2.5:14b</code>."
        )
    else:
        icon_name, message = "done", "La IA está lista."
    return f'<p class="ai-status ai-{icon_name}" role="status">{icon(icon_name)}<span>{message}</span></p>'


# ------------------------------------------------------------------ progress
def render_progress(documents: list[DocumentProgress]) -> str:
    if not documents:
        return (
            '<div class="empty-state"><p><strong>Aquí verás tus apuntes.</strong></p>'
            "<p>Carga uno o varios PDFs y pulsa «Crear apuntes». Suele tardar entre 1 y "
            "5 minutos por documento.</p></div>"
        )
    rows = "".join(_render_document(document) for document in documents)
    return f'<ul class="documents">{rows}</ul>'


def render_announcement(documents: list[DocumentProgress]) -> str:
    """Short text for screen readers: only documents that already have an outcome."""
    return "".join(
        f"<p>{escape(document.name)}: {_describe_state(document)}</p>"
        for document in documents
        if document.stage in (Stage.DONE, Stage.FAILED)
    )


def _render_document(document: DocumentProgress) -> str:
    details = ""
    if document.stage in (Stage.SUMMARIZING, Stage.OVERVIEW):
        details = _render_progress_bar(document)
    if document.warnings:
        details += _render_list("warnings", document.warnings)
    if document.notices:
        details += _render_list("notices", document.notices)
    return (
        f'<li class="document">{icon(_choose_icon(document))}<div>'
        f'<p class="document-name">{escape(document.name)}</p>'
        f'<p class="document-state">{_describe_state(document)}</p>{details}</div></li>'
    )


def _render_list(css_class: str, texts: list[str]) -> str:
    entries = "".join(f"<li>{escape(text)}</li>" for text in texts)
    return f'<ul class="{css_class}">{entries}</ul>'


def _choose_icon(document: DocumentProgress) -> str:
    if document.stage is Stage.DONE:
        return "warning" if document.warnings else "done"
    return {Stage.WAITING: "waiting", Stage.FAILED: "failed"}.get(
        document.stage, "working"
    )


def _describe_state(document: DocumentProgress) -> str:
    if document.stage is Stage.SUMMARIZING:
        state = f"Resumiendo parte {document.current_part} de {document.part_count}"
        return f"{state}. {_describe_time_left(document.seconds_left)}".strip()
    if document.stage is Stage.DONE:
        outcome = "Guardado con avisos" if document.warnings else "Guardado"
        return f"{outcome} como <strong>{escape(document.note_path.name)}</strong>"
    if document.stage is Stage.FAILED:
        return escape(document.error or "")
    return {
        Stage.WAITING: "En espera",
        Stage.READING: "Leyendo el PDF",
        Stage.OVERVIEW: "Escribiendo el resumen general",
    }[document.stage]


def _describe_time_left(seconds_left: float | None) -> str:
    if seconds_left is None:
        return ""
    if seconds_left < 60:
        return "Falta menos de 1 min."
    return f"Faltan unos {round(seconds_left / 60)} min."


def _render_progress_bar(document: DocumentProgress) -> str:
    finished_parts = document.current_part - 1
    if document.stage is Stage.OVERVIEW:
        finished_parts = document.part_count
    percent = round(100 * finished_parts / document.part_count)
    return (
        f'<div class="progress-track" role="progressbar" aria-valuemin="0" '
        f'aria-valuemax="100" aria-valuenow="{percent}" '
        f'aria-label="Avance de {escape(document.name)}">'
        f'<span style="transform: scaleX({percent / 100})"></span></div>'
    )


# ------------------------------------------------------------------- preview
def render_note_preview(document: DocumentProgress | None) -> str:
    if document is None or document.overview is None:
        return ""
    blocks = []
    if document.overview.resumen:
        blocks.append(f'<p class="note-overview">{escape(document.overview.resumen)}</p>')
    concepts_by_section = merge_repeated_concepts(document.sections)
    for section, concepts in zip(document.sections, concepts_by_section):
        points = "".join(f"<li>{escape(point)}</li>" for point in section.puntos_clave)
        definitions = "".join(
            f"<div><dt>{escape(concept.termino)}</dt>"
            f"<dd>{escape(concept.definicion)}</dd></div>"
            for concept in concepts
        )
        blocks.append(f"<h3>{escape(section.titulo)}</h3>")
        blocks.append(f"<ul>{points}</ul>" if points else "")
        blocks.append(f"<dl>{definitions}</dl>" if definitions else "")
    cards = merge_repeated_cards(document.sections)
    if cards:
        blocks.append("<h3>Tarjetas de repaso</h3>")
    for card in cards:
        blocks.append(
            f'<details class="card"><summary>{escape(card.pregunta)}</summary>'
            f"<p>{escape(card.respuesta)}</p></details>"
        )
    return f'<article class="note">{"".join(blocks)}</article>'


def render_message(text: str) -> str:
    return f'<p class="message" role="alert">{icon("warning")}<span>{escape(text)}</span></p>'
